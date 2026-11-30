# -*- coding: utf-8 -*-
"""Windows 桌面 UI 自动化 + 后台截图的最小工具集。

只依赖标准库 ctypes 与 Pillow。按「通用底层」设计，不含任何具体应用
（SSMS / VS Code / 浏览器）的知识；应用相关的定位规则写进蓝图 JSON。

对外接口：
    windows()                       枚举可见顶层窗口
    find(kw=None, cls=None)         按标题关键字或类名找窗口，返回列表
    bring_front(hwnd, maximize)     还原/最大化并置于前台
    send_text(hwnd, text, ...)      通过剪贴板把文本粘贴进当前焦点控件
    press(hwnd, *keys)              模拟按键，支持 'ctrl+a' / 'f5' / 'enter'
    type_text(hwnd, s)              逐字符键入（不走剪贴板，忌中文）
    click_rel(hwnd, cx, cy)         整窗相对坐标单击（96 DPI 的 CSS 坐标）
    click_png(hwnd, px, py)         按截图上的物理像素坐标单击（截图上量的坐标走这个）
    is_foreground(hwnd)             校验窗口是否真的在前台（点击前必查）
    shot_sha1(hwnd, path)           截图并返回 sha1，判断这一步有没有生效
    capture(hwnd, path)             PrintWindow 后台截图（窗口被遮挡也能截）
    crop(path, out, rect)           按像素矩形裁剪
    auto_trim(path, out, ...)       按颜色特征自动裁掉边框/菜单栏/状态栏

命令行（便于单步调试，不必写脚本）：
    python winui.py list
    python winui.py cap  out.png --title "记事本"
    python winui.py crop in.png out.png 11 40 -11 -30
"""
import ctypes
import os
import sys
import time
from ctypes import wintypes

try:
    from PIL import Image
except ImportError:
    raise SystemExit('缺少 Pillow：python -m pip install pillow')

user32 = ctypes.WinDLL('user32', use_last_error=True)
gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# 不声明 DPI 感知时，高缩放屏幕上 GetWindowRect 返回的是虚拟坐标，
# 与实际像素对不上，截出来的图会缺一块。
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    user32.SetProcessDPIAware()

SW_RESTORE = 9
SW_MAXIMIZE = 3
KEYEVENTF_KEYUP = 0x2
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


# ---------------------------------------------------------------- 窗口
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ('biSize', wintypes.DWORD),
        ('biWidth', wintypes.LONG),
        ('biHeight', wintypes.LONG),
        ('biPlanes', wintypes.WORD),
        ('biBitCount', wintypes.WORD),
        ('biCompression', wintypes.DWORD),
        ('biSizeImage', wintypes.DWORD),
        ('biXPelsPerMeter', wintypes.LONG),
        ('biYPelsPerMeter', wintypes.LONG),
        ('biClrUsed', wintypes.DWORD),
        ('biClrImportant', wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', wintypes.DWORD * 3)]


def windows():
    """枚举所有可见且有标题的顶层窗口 -> [(hwnd, 标题, 类名, (x,y,w,h))]"""
    out = []
    EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        out.append((hwnd, buf.value, cls.value,
                    (r.left, r.top, r.right - r.left, r.bottom - r.top)))
        return True

    user32.EnumWindows(EnumProc(cb), 0)
    return out


def find(kw=None, cls=None, exclude=()):
    """按标题关键字（不区分大小写）/ 类名找窗口。

    注意：不要按尺寸过滤。窗口最小化时 GetWindowRect 返回 (-32000,-32000,237,39)，
    这是 Windows 的「已最小化」哨兵值，尺寸过滤会把最小化的目标窗口漏掉。
    """
    hits = []
    for hwnd, title, cname, rect in windows():
        if kw and kw.lower() not in title.lower():
            continue
        if cls and cls.lower() not in cname.lower():
            continue
        if any(x.lower() in title.lower() for x in exclude):
            continue
        hits.append((hwnd, title, cname, rect))
    return hits


def is_minimized(hwnd):
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left <= -30000 or r.top <= -30000


def bring_front(hwnd, maximize=True, settle=0.45):
    """还原或最大化窗口并置于前台。最小化状态下必须先 ShowWindow，否则尺寸无效。"""
    user32.ShowWindow(hwnd, SW_MAXIMIZE if maximize else SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(settle)


# ---------------------------------------------------------------- 剪贴板
def _clip_set(text):
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]

    if not user32.OpenClipboard(None):
        raise RuntimeError('OpenClipboard 失败，可能有其他程序占着剪贴板')
    try:
        user32.EmptyClipboard()
        buf = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(buf)
        # 必须 GMEM_MOVEABLE：剪贴板只接受可移动内存块，固定内存会让 SetClipboardData 失败
        h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        p = kernel32.GlobalLock(h)
        ctypes.memmove(p, buf, size)
        kernel32.GlobalUnlock(h)
        user32.SetClipboardData(CF_UNICODETEXT, ctypes.c_void_p(h))
    finally:
        user32.CloseClipboard()


def _clip_get():
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    if not user32.OpenClipboard(None):
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------- 键盘
VK = {
    'ctrl': 0x11, 'shift': 0x10, 'alt': 0x12,
    'esc': 0x1B, 'enter': 0x0D, 'tab': 0x09, 'space': 0x20,
    'home': 0x24, 'end': 0x23, 'delete': 0x2E, 'backspace': 0x08,
    'up': 0x26, 'down': 0x28, 'left': 0x25, 'right': 0x27,
}
for i in range(1, 13):
    VK['f%d' % i] = 0x6F + i          # F1=0x70 ... F12=0x7B


def _vk(k):
    k = k.lower()
    if k in VK:
        return VK[k]
    if len(k) == 1:
        return ord(k.upper())
    raise ValueError('未知按键：%r' % k)


def _key_down(vk):
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.02)


def _key_up(vk):
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.02)


def tap(vk, hold=0.02):
    _key_down(vk)
    time.sleep(hold)
    _key_up(vk)


def press(hwnd, *keys):
    """模拟按键，每个参数可以是一组用 + 连接的名字：press(h, 'ctrl+a') / press(h, 'f5')。

    不用 SendInput：它要求按位精确的 INPUT 结构体数组，Python 里 sizeof 在
    32/64 位下不同，极易算出错误偏移（报 error 87 参数错误）。
    keybd_event 只吃整数参数，不会踩这个坑。
    """
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.12)
    for spec in keys:
        parts = [p.strip() for p in spec.split('+') if p.strip()]
        mods = [_vk(p) for p in parts[:-1]]
        main = _vk(parts[-1])
        for m in mods:
            _key_down(m)
        tap(main)
        for m in reversed(mods):
            _key_up(m)
        time.sleep(0.08)


def type_text(hwnd, s, per_char=0.01):
    """逐字符键入。只适合 ASCII；中文请走 send_text（剪贴板）。"""
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.1)
    for ch in s:
        tap(_vk(ch) if len(ch.strip()) else 0x20)
        time.sleep(per_char)


def send_text(hwnd, text, select_all=True, paste_wait=0.55, maximize=True):
    """把文本写进剪贴板，用 Ctrl+A / Ctrl+V 灌进当前焦点控件。

    select_all=True 时先全选，覆盖原内容而不是追加。
    maximize=False 保留窗口当前尺寸（报告截图通常要原始窗口大小，不要全屏）。
    返回原始剪贴板内容，便于结束后还原。
    """
    bring_front(hwnd, maximize=maximize)
    old = None
    try:
        old = _clip_get()
    except Exception:
        pass
    _clip_set(text.rstrip() + '\n')
    time.sleep(0.25)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.15)
    press(hwnd, 'ctrl+home')
    if select_all:
        press(hwnd, 'ctrl+a')
    press(hwnd, 'ctrl+v')
    time.sleep(paste_wait)
    return old


def restore_clip(text):
    if text is None:
        return
    try:
        _clip_set(text)
    except Exception:
        pass


# ---------------------------------------------------------------- 鼠标
class POINT(ctypes.Structure):
    _fields_ = [('x', wintypes.LONG), ('y', wintypes.LONG)]


user32.GetDpiForWindow.restype = wintypes.UINT


def click_rel(hwnd, cx, cy):
    """在窗口内单击。cx/cy 是**整窗坐标**（原点在窗口左上角，与 PrintWindow 截图同一坐标系），
    内部按窗口 DPI 换算成屏幕坐标。

    注意：这里用整窗坐标而不是客户区坐标，是为了和截图对齐 ——
    在截图上量出的 (x, y) 可以直接传进来，不必减标题栏高度。
    """
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    try:
        d = user32.GetDpiForWindow(hwnd) or 96
    except Exception:
        d = 96
    sx = r.left + int(cx * d / 96.0)
    sy = r.top + int(cy * d / 96.0)
    user32.SetCursorPos(sx, sy)
    time.sleep(0.08)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.12)
    return sx, sy


def click_png(hwnd, px, py):
    """在**截图像素**坐标上单击。

    PrintWindow 出来的是物理像素，而 click_rel 收的是 96 DPI 的 CSS 坐标。
    150% 缩放时两者差 1.5 倍：把截图上的坐标直接喂给 click_rel，会系统性地
    偏左偏上，表现为「点了没反应」或点到隔壁控件（实测点「输入框」点到了侧栏）。
    凡是坐标从截图上量的，一律走这个函数。
    """
    try:
        d = user32.GetDpiForWindow(hwnd) or 96
    except Exception:
        d = 96
    return click_rel(hwnd, px * 96.0 / d, py * 96.0 / d)


def is_foreground(hwnd):
    """当前前台窗口是不是它。

    SetForegroundWindow 在后台进程里经常静默失败（返回非 0 但不生效），
    点击会落到别人身上。点击前查一次，不然会得到「点了但界面没动」的假象。
    """
    user32.GetForegroundWindow.restype = wintypes.HWND
    return int(user32.GetForegroundWindow() or 0) == int(hwnd)


def shot_sha1(hwnd, path):
    """截图并返回 sha1，用来判断这一步到底有没有生效。

    连续两步 sha1 相同 = 界面没变 = 没点到 / 输入没进去 / 被别的窗口吃掉，
    这时不要继续下一步，回头查前台窗口和坐标。
    """
    import hashlib
    capture(hwnd, path)
    with open(path, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def click_client(hwnd, cx, cy):
    """在窗口**客户区**坐标单击（不含标题栏/边框）。适合按控件相对位置点击。"""
    pt = POINT(int(cx), int(cy))
    try:
        d = user32.GetDpiForWindow(hwnd) or 96
    except Exception:
        d = 96
    pt.x = int(cx * d / 96.0)
    pt.y = int(cy * d / 96.0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    user32.SetCursorPos(pt.x, pt.y)
    time.sleep(0.08)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.12)
    return pt.x, pt.y


# ---------------------------------------------------------------- 截图
def capture(hwnd, path):
    """用 PrintWindow 把窗口画进内存 DC，再读成 PIL 图并存盘。

    PrintWindow 的意义：窗口被其他窗口遮挡、甚至不在最前，也能拿到完整内容。
    屏幕拷贝（ImageGrab / BitBlt 屏 DC）在遮挡时拿到的是遮挡物。
    第三个参数必须是 2 = PW_RENDERFULLCONTENT，否则 WPF/Chromium 这类自绘窗口
    只画出非客户区，编辑器区域全白。
    """
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0 or r.left <= -30000:
        raise RuntimeError('窗口尺寸异常 %dx%d @(%d,%d)，可能已最小化' % (w, h, r.left, r.top))

    hdc_screen = user32.GetWindowDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    gdi32.SelectObject(hdc_mem, hbmp)
    ok = user32.PrintWindow(hwnd, hdc_mem, 2)

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    # 负数 = top-down，否则图像上下颠倒
    bmi.bmiHeader.biHeight = -h
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0

    buf = ctypes.create_string_buffer(w * h * 4)
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

    # GDI 对象必须显式释放，进程句柄配额只有 1 万，泄漏几十次后截图就开始失败
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_screen)

    if got == 0:
        raise RuntimeError('GetDIBits 失败')

    # DIB 是 BGRA，写成 RGBA 会得到蓝红互换的图
    img = Image.frombuffer('RGBA', (w, h), buf, 'raw', 'BGRA', 0, 1).convert('RGB')
    d = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(d):
        os.makedirs(d)
    img.save(path)
    return ok, img.size


# ---------------------------------------------------------------- 裁剪
def crop(path, out, rect, scale=1.0):
    """按像素矩形裁剪。rect = (left, top, right, bottom)，负数表示距右/下边缘。

    scale 只影响输出尺寸（缩略图用），默认 1.0 保持原像素，截图里的字不会糊。
    """
    im = Image.open(path).convert('RGB')
    w, h = im.size
    l, t, r, b = rect
    if l < 0:
        l += w
    if r <= 0:
        r += w
    if t < 0:
        t += h
    if b <= 0:
        b += h
    im2 = im.crop((max(0, l), max(0, t), min(w, r), min(h, b)))
    if scale != 1.0:
        im2 = im2.resize((int(im2.width * scale), int(im2.height * scale)), Image.LANCZOS)
    d = os.path.dirname(os.path.abspath(out))
    if not os.path.isdir(d):
        os.makedirs(d)
    im2.save(out)
    return im2.size


def auto_trim(path, out, frame_color=None, band_color=None, gutter_color=None,
              find_band_x=400, find_gutter_y_ratio=0.4):
    """按颜色特征自动裁掉窗口边框、菜单栏、工具栏、状态栏。

    frame_color   窗口外框/标题栏底色，用来确定边框宽度
    band_color    内容区顶部那条「标签栏」底色，裁切从它开始 —— 这一条决定
                  是否会把菜单栏和工具栏裁掉，通常要实测取色
    gutter_color  内容区左侧分隔线颜色，用来定位左侧面板边界

    任一颜色没给就跳过对应判断，退化为只裁掉最外面的边框。
    """
    im = Image.open(path).convert('RGB')
    w, h = im.size
    px = im.load()

    left = top = 0
    right = w
    bottom = h

    frame = 0
    if frame_color:
        for x in range(0, min(80, w)):
            if px[x, int(h * 0.4)] == tuple(frame_color):
                frame = x
                break
    left, top = frame, frame
    right, bottom = w - frame, h - frame

    if gutter_color:
        g = None
        y = int(h * find_gutter_y_ratio)
        for x in range(frame + 20, int(w * 0.4)):
            if px[x, y] == tuple(gutter_color):
                g = x
                break
        if g is not None:
            left = max(frame, g - 20)     # 左侧只留一条窄边

    if band_color:
        probe_x = min(w - 1, left + find_band_x)
        band = [y for y in range(0, 400) if px[probe_x, y] == tuple(band_color)]
        if band:
            top = band[0]                 # 从标签栏开始，菜单栏/工具栏被裁掉

    if frame_color:
        probe_x = min(w - 1, left + 200)
        for y in range(h - 1, int(h * 0.75), -1):
            if px[probe_x, y] == tuple(frame_color):
                bottom = y                # 状态栏上沿
                break

    return crop(path, out, (left, top, right, bottom))


# ---------------------------------------------------------------- CLI
def _main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'list'
    if cmd == 'list':
        for hwnd, title, cls, rect in windows():
            print('%10s | %-28s | %-45s | %s' % (hwnd, rect, cls[:45], title[:80]))
        return

    def arg(flag, default=None):
        if flag in sys.argv:
            return sys.argv[sys.argv.index(flag) + 1]
        return default

    if cmd == 'cap':
        out = sys.argv[2]
        kw = arg('--title') or arg('--class')
        by_cls = '--class' in sys.argv
        hits = find(cls=kw) if by_cls else find(kw=kw)
        if not hits:
            print('找不到窗口：', kw)
            return
        hwnd = hits[0][0]
        bring_front(hwnd, maximize=('--no-max' not in sys.argv))
        time.sleep(0.4)
        print(capture(hwnd, out), '->', out)
        return

    if cmd == 'crop':
        src, dst = sys.argv[2], sys.argv[3]
        nums = [int(x) for x in sys.argv[4:8]]
        print(crop(src, dst, tuple(nums)), '->', dst)
        return

    print(__doc__)


if __name__ == '__main__':
    _main()
