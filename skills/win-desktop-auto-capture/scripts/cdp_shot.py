# -*- coding: utf-8 -*-
"""后台驱动 Chromium 系程序：不激活窗口也能打开页面、执行脚本、截图。

为什么另起一个进程而不是操作现有窗口：
    Windows 把真实输入（SendInput / keybd_event）只投给前台窗口，
    往 Chromium 窗口 PostMessage 按键会被它的输入管线丢掉（实测地址栏 0 变化）。
    所以「不激活还想操作」只有一条稳的路：让程序自己开调试端口，
    用 DevTools 协议（CDP）让它干活，截图由渲染进程直接出图。

    这样做的好处：
      - 不需要目标窗口在前台，也不存在抢焦点
      - 窗口可以完全不存在（--headless=new）
      - 截图是渲染结果而不是屏幕像素，被遮挡、被最小化都不影响

    代价：这是「另一个同类进程」里的事，不是你屏幕上那个窗口里的事。
    profile 是新的就没有登录态；单实例程序（微信、QQ）开不了副本。

只依赖标准库：WebSocket 客户端手写（RFC 6455 客户端掩码帧），不用 pip 装 websockets。

命令行：
    python cdp_shot.py shot out.png "https://example.com"
    python cdp_shot.py shot out.png "https://example.com" --wait ".video-list" --delay 2
    python cdp_shot.py shot out.png "https://example.com" --full        # 整页长图
    python cdp_shot.py shot out.png "https://example.com" --js-file act.js
    python cdp_shot.py eval "document.title" --url "https://example.com"

参数：
    --browser edge|chrome|<exe 路径>   默认 edge
    --size 1680x1050                   视口与截图像素（deviceScaleFactor=1）
    --show   不用无头，窗口挪到屏幕外（启动瞬间仍会改一次前台，退出后恢复）
    --profile <目录>                    复用登录态时指到复制出来的 profile
    --wait <选择器>                     等这个元素出现再截图
    --delay <秒>                        加载完成后再等一会儿（动画/懒加载）
    --js <代码> / --js-file <文件>      截图前执行的脚本（CJK 走文件，避免控制台编码）
    --timeout <秒>                      单步超时，默认 30
"""
import argparse
import base64
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'


# ------------------------------------------------------------------ 启动
def resolve_browser(name):
    if os.path.exists(name):
        return name
    n = name.lower()
    candidates = {
        'edge': [EDGE, r'C:\Program Files\Microsoft\Edge\Application\msedge.exe'],
        'chrome': [CHROME, r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
                   os.path.expandvars(r'%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe')],
    }
    for p in candidates.get(n, []):
        if os.path.exists(p):
            return p
    raise SystemExit('找不到浏览器可执行文件：%s' % name)


def launch(exe, width, height, headless=True, profile=None, extra=()):
    """起一个带调试端口的实例，返回 (进程, 调试端口, profile 目录)。

    端口用 0 让系统分配，真实端口写在 profile 目录下的 DevToolsActivePort 里，
    比固定 9222 稳：不会撞上别的程序，也不怕上次没退干净。
    """
    profile = profile or os.path.join(tempfile.gettempdir(), 'cdp-' + uuid.uuid4().hex[:8])
    os.makedirs(profile, exist_ok=True)
    args = [exe,
            '--remote-debugging-port=0',
            '--user-data-dir=' + profile,
            '--no-first-run', '--no-default-browser-check',
            '--disable-gpu', '--hide-scrollbars',
            '--window-size=%d,%d' % (width, height)]
    if headless:
        args.append('--headless=new')
    else:
        # 有窗口但放到屏幕外：需要看真实渲染、或要 PrintWindow 截整窗时用。
        # 注意它仍然是一次窗口创建，实测前台会短暂变成无标题的过渡窗口，退出后恢复。
        args += ['--window-position=-32768,-32768']
    args += list(extra)
    args.append('about:blank')
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    port_file = os.path.join(profile, 'DevToolsActivePort')
    for _ in range(200):  # 最多 20 秒
        if proc.poll() is not None:
            raise SystemExit('浏览器启动即退出，退出码 %s' % proc.returncode)
        if os.path.exists(port_file):
            try:
                lines = open(port_file, encoding='utf-8').read().splitlines()
                if lines:
                    return proc, int(lines[0]), profile
            except (OSError, ValueError, IndexError):
                pass
        time.sleep(0.1)
    proc.kill()
    raise SystemExit('等不到 DevToolsActivePort，浏览器没起来')


def http_json(port, path, method='GET'):
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (port, path), method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode('utf-8'))


# ------------------------------------------------------- 最小 WebSocket 客户端
def _ws_connect(host, port, path, timeout=15):
    s = socket.create_connection((host, port), timeout=timeout)
    key = base64.b64encode(os.urandom(16)).decode()
    req = ('GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n'
           'Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n'
           'Sec-WebSocket-Version: 13\r\n\r\n' % (path, host, port, key))
    s.sendall(req.encode())
    head = b''
    while b'\r\n\r\n' not in head:
        chunk = s.recv(4096)
        if not chunk:
            raise ConnectionError('WebSocket 握手被断开')
        head += chunk
    if b' 101 ' not in head.split(b'\r\n')[0]:
        raise ConnectionError('WebSocket 握手失败：%r' % head.split(b'\r\n')[0])
    return s


def _ws_send(s, opcode, payload):
    header = bytes([0x80 | opcode])
    n = len(payload)
    if n < 126:
        header += bytes([0x80 | n])
    elif n < 65536:
        header += bytes([0x80 | 126]) + struct.pack('!H', n)
    else:
        header += bytes([0x80 | 127]) + struct.pack('!Q', n)
    mask = os.urandom(4)  # 客户端发的帧必须掩码，不掩码服务端直接断开
    s.sendall(header + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))


def _recv_exact(s, n):
    buf = b''
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise ConnectionError('连接已关闭')
        buf += chunk
    return buf


def _ws_recv(s):
    data = b''
    while True:
        b1, b2 = _recv_exact(s, 2)
        opcode = b1 & 0x0F
        fin = b1 & 0x80
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack('!H', _recv_exact(s, 2))[0]
        elif n == 127:
            n = struct.unpack('!Q', _recv_exact(s, 8))[0]
        mask = _recv_exact(s, 4) if b2 & 0x80 else None
        payload = _recv_exact(s, n) if n else b''
        if mask:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        if opcode == 0x8:
            raise ConnectionError('服务端关闭了连接')
        if opcode == 0x9:  # ping
            _ws_send(s, 0xA, payload)
            continue
        if opcode == 0xA:
            continue
        data += payload
        if fin:
            return data


# ------------------------------------------------------------------ CDP
class CDP:
    def __init__(self, ws_url):
        _, rest = ws_url.split('://', 1)
        hostport, path = rest.split('/', 1)
        host, port = hostport.split(':')
        self.sock = _ws_connect(host, int(port), '/' + path)
        self.next_id = 0

    def call(self, method, **params):
        self.next_id += 1
        mid = self.next_id
        _ws_send(self.sock, 0x1, json.dumps({'id': mid, 'method': method,
                                             'params': params}).encode('utf-8'))
        while True:
            msg = json.loads(_ws_recv(self.sock).decode('utf-8'))
            if msg.get('id') != mid:
                continue  # 事件帧，跳过
            if 'error' in msg:
                raise RuntimeError('%s 失败：%s' % (method, msg['error']))
            return msg.get('result', {})

    def close(self):
        try:
            _ws_send(self.sock, 0x8, b'')
        except OSError:
            pass
        self.sock.close()


def page_target(port, timeout=20):
    """取第一个 page 类型的 target。about:blank 那个就是我们要用的标签页。

    DevToolsActivePort 落盘比 HTTP 端点就绪更早，刚起来那一两百毫秒里
    连接会被直接重置，所以这里必须吞掉异常重试。
    """
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            for t in http_json(port, '/json/list'):
                if t.get('type') == 'page' and t.get('webSocketDebuggerUrl'):
                    return t['webSocketDebuggerUrl']
        except (OSError, ValueError) as e:
            last = e
        time.sleep(0.25)
    raise SystemExit('拿不到 page target（最后一次错误：%r）' % (last,))


def open_page(cdp, url, width, height, wait=None, delay=0.0, timeout=30):
    cdp.call('Page.enable')
    cdp.call('Emulation.setDeviceMetricsOverride', width=width, height=height,
             deviceScaleFactor=1, mobile=False)
    cdp.call('Page.navigate', url=url)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st = cdp.call('Runtime.evaluate', expression='document.readyState',
                          returnByValue=True)['result'].get('value')
        except RuntimeError:
            st = None
        if st == 'complete':
            break
        time.sleep(0.2)
    if wait:
        expr = ('!!document.querySelector(%s)' % json.dumps(wait))
        while time.time() < deadline:
            try:
                if cdp.call('Runtime.evaluate', expression=expr,
                            returnByValue=True)['result'].get('value'):
                    break
            except RuntimeError:
                pass
            time.sleep(0.2)
        else:
            print('[warn] 等不到元素 %s，照常截图' % wait, file=sys.stderr)
    if delay:
        time.sleep(delay)


def screenshot(cdp, path, full=False):
    r = cdp.call('Page.captureScreenshot', format='png', captureBeyondViewport=full,
                 fromSurface=True)
    data = base64.b64decode(r['data'])
    os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)
    return len(data)


def parse_size(s):
    w, _, h = s.lower().partition('x')
    return int(w), int(h)


def main():
    ap = argparse.ArgumentParser(description='后台驱动 Chromium 系程序并截图')
    sub = ap.add_subparsers(dest='cmd', required=True)

    def common(p):
        p.add_argument('--browser', default='edge')
        p.add_argument('--size', default='1680x1050')
        p.add_argument('--show', action='store_true', help='有窗口，但放到屏幕外')
        p.add_argument('--profile', default=None)
        p.add_argument('--wait', default=None, help='等这个 CSS 选择器出现')
        p.add_argument('--delay', type=float, default=0.8)
        p.add_argument('--js', default=None)
        p.add_argument('--js-file', default=None)
        p.add_argument('--timeout', type=float, default=30)

    p_shot = sub.add_parser('shot', help='打开页面并截图')
    p_shot.add_argument('out')
    p_shot.add_argument('target', help='URL')
    common(p_shot)
    p_shot.add_argument('--full', action='store_true', help='整页长图')

    p_eval = sub.add_parser('eval', help='在页面里执行脚本并打印返回值')
    p_eval.add_argument('target', help='JavaScript 表达式')
    p_eval.add_argument('--url', default='about:blank')
    common(p_eval)

    a = ap.parse_args()
    width, height = parse_size(a.size)
    exe = resolve_browser(a.browser)
    proc, port, profile = launch(exe, width, height, headless=not a.show, profile=a.profile)
    cdp = None
    try:
        cdp = CDP(page_target(port))
        if a.cmd == 'shot':
            open_page(cdp, a.target, width, height, a.wait, a.delay, a.timeout)
        else:
            open_page(cdp, a.url, width, height, a.wait, a.delay, a.timeout)
        js = a.js
        if a.js_file:
            with open(a.js_file, encoding='utf-8') as f:
                js = f.read()
        if a.cmd == 'eval':
            res = cdp.call('Runtime.evaluate', expression=js or a.target,
                           awaitPromise=True, returnByValue=True)
            print(json.dumps(res.get('result', {}).get('value'), ensure_ascii=False))
        else:
            if js:
                print(cdp.call('Runtime.evaluate', expression=js, awaitPromise=True,
                               returnByValue=True).get('result', {}).get('value'))
                time.sleep(0.4)
            n = screenshot(cdp, a.out, full=a.full)
            print('%s  %d KB' % (a.out, n // 1024))
    finally:
        if cdp:
            try:
                cdp.call('Browser.close')
            except Exception:
                pass
            cdp.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == '__main__':
    main()
