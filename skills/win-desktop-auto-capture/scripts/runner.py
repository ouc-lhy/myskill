# -*- coding: utf-8 -*-
"""按蓝图 JSON 批量执行桌面任务并自动截图。

蓝图（blueprint.json）结构：
{
  "window":   {"title": "SQL Server Management Studio"},   // 目标窗口标题关键字
  "app":      "ssms",                                       // 见 PRESETS，决定按键序列与裁剪色
  "outdir":   "截图",                                        // 相对工作目录
  "wait":     2.0,                                          // 每条任务执行后等待秒数
  "crop":     {"frame": [167,198,219], "band": [200,219,233],
               "gutter": [157,186,206]},                    // 留空则用 PRESETS[app]
  "tasks": [
     {"file": "4-1-(2)_主键重复", "desc": "四-1 第(2) 重复主键", "input": "SQL 或要发送的文本"},
     ...
  ]
}

用法：
    python runner.py plan   蓝图.json         列出任务，不执行
    python runner.py probe  蓝图.json         只截一张当前窗口，用来校准 crop 颜色
    python runner.py cap    蓝图.json 3        执行第 3 条
    python runner.py run    蓝图.json         从第 1 条跑到最后
    python runner.py run    蓝图.json --from 5
    python runner.py list                     列出所有预置应用

设计原则：
  * 每条任务的 input 自己负责「可重复执行」（建对象前先 DROP、插数据前先判断存在），
    runner 不管幂等，因为不同应用的幂等手段完全不同。
  * 一条任务只产出一张图：要让结果区只有一个结果集，就在 input 里控制只跑一个批次。
"""
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import winui

# 各应用的按键序列与裁剪特征色。新应用往这里加一条即可。
PRESETS = {
    'ssms': {
        'desc': 'SQL Server Management Studio',
        'select_all': True,
        'keys': ['ctrl+home', 'ctrl+a', 'ctrl+v', 'f5'],
        'pre_shot': ['esc'],
        'crop': {'frame': [167, 198, 219], 'band': [200, 219, 233],
                 'gutter': [157, 186, 206]},
        'wait': 2.0,
    },
    'vscode': {
        'desc': 'VS Code（终端执行）',
        'select_all': True,
        'keys': ['ctrl+a', 'ctrl+v'],
        'pre_shot': ['esc'],
        'crop': {},
        'wait': 0.8,
    },
    'notepad': {
        'desc': '记事本（Win11 标题可能是「无标题 - Notepad」，建议用 --window-class 匹配）',
        'select_all': True,
        'keys': ['ctrl+a', 'ctrl+v'],
        'pre_shot': [],
        'crop': {},
        'wait': 0.5,
        'window_class': 'Notepad',
    },
    'raw': {
        'desc': '不自动按键，只把文本放进剪贴板，由调用方自己控制',
        'select_all': False,
        'keys': ['ctrl+v'],
        'pre_shot': [],
        'crop': {},
        'wait': 1.0,
    },
}


def load(path):
    with io.open(path, encoding='utf-8') as f:
        return json.load(f)


def resolve_bp(bp):
    app = bp.get('app', 'raw')
    pre = dict(PRESETS.get(app, PRESETS['raw']))
    crop_cfg = pre.get('crop', {}).copy()
    crop_cfg.update(bp.get('crop') or {})       # 蓝图里写的颜色优先
    pre['crop'] = crop_cfg
    if 'wait' in bp:
        pre['wait'] = bp['wait']
    return pre


def locate(bp):
    w = bp.get('window', {})
    kw, cls = w.get('title', ''), w.get('class', '')
    if not kw and not cls:
        print('蓝图缺少 window.title 或 window.class。')
        return None
    hits = winui.find(kw=kw or None, cls=cls or None)
    if not hits:
        print('找不到窗口（title=%r class=%r）。用 `python winui.py list` 看实际标题/类名。' % (kw, cls))
        return None
    if len(hits) > 1:
        print('命中 %d 个窗口，取第一个：%s' % (len(hits), hits[0][1][:90]))
    return hits[0][0]


def shot(hwnd, out_path, pre_shot, crop_cfg):
    """截图 → 按颜色特征裁剪。返回最终尺寸。"""
    for k in pre_shot:
        winui.press(hwnd, k)          # 收起补全窗口等浮层，否则会挡住内容
    time.sleep(0.3)
    raw = out_path + '.raw.png'
    winui.capture(hwnd, raw)

    if any(crop_cfg.get(k) for k in ('frame', 'band', 'gutter')):
        size = winui.auto_trim(raw, out_path,
                               frame_color=crop_cfg.get('frame'),
                               band_color=crop_cfg.get('band'),
                               gutter_color=crop_cfg.get('gutter'))
    else:
        size = winui.crop(raw, out_path, (0, 0, 0, 0))
    try:
        os.remove(raw)
    except OSError:
        pass
    return size


def run_task(hwnd, bp, pre, idx, task, outdir):
    name = task.get('file') or ('task%02d' % idx)
    out = os.path.join(outdir, name + '.png')
    print('==> [%d] %s  %s' % (idx, name, task.get('desc', '')), flush=True)

    # 蓝图里 maximize 默认 False：报告截图要窗口原始尺寸，全屏会把内容拉得太散
    maximize = bp.get('maximize', False)

    old = None
    try:
        old = winui.send_text(hwnd, task.get('input', ''),
                              select_all=pre['select_all'], maximize=maximize)
        for k in pre['keys']:
            winui.press(hwnd, k)
            time.sleep(0.05)
        time.sleep(pre['wait'])
        size = shot(hwnd, out, pre['pre_shot'], pre['crop'])
        print('    saved %s  %s' % (out, size), flush=True)
    finally:
        winui.restore_clip(old)
    return out


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'help'

    if cmd == 'list':
        for k, v in PRESETS.items():
            print('%-10s %s' % (k, v['desc']))
        return

    if cmd in ('plan', 'probe', 'cap', 'run') and len(sys.argv) > 2:
        bp_path = sys.argv[2]
    else:
        print(__doc__)
        return

    bp = load(bp_path)
    pre = resolve_bp(bp)
    base = os.path.dirname(os.path.abspath(bp_path))
    outdir = os.path.join(base, bp.get('outdir', '截图'))
    if not os.path.isdir(outdir):
        os.makedirs(outdir)

    tasks = bp.get('tasks', [])

    if cmd == 'plan':
        for i, t in enumerate(tasks, 1):
            print('%2d  %-42s %s' % (i, t.get('file', ''), t.get('desc', '')))
        print('共 %d 条，输出目录 %s' % (len(tasks), outdir))
        return

    hwnd = locate(bp)
    if hwnd is None:
        return

    if cmd == 'probe':
        winui.bring_front(hwnd, maximize=bp.get('maximize', False))
        time.sleep(0.5)
        out = os.path.join(outdir, '_probe.png')
        print(winui.capture(hwnd, out), '->', out)
        print('看这张图，量出外框/标签栏/分隔线的 RGB，写进蓝图 crop 字段。')
        return

    if cmd == 'cap':
        idx = int(sys.argv[3])
        run_task(hwnd, bp, pre, idx, tasks[idx - 1], outdir)
        return

    start = 1
    if '--from' in sys.argv:
        start = int(sys.argv[sys.argv.index('--from') + 1])
    for i in range(start, len(tasks) + 1):
        run_task(hwnd, bp, pre, i, tasks[i - 1], outdir)


if __name__ == '__main__':
    main()
