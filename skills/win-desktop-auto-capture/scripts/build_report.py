# -*- coding: utf-8 -*-
"""从蓝图 + 截图目录生成实验报告 Markdown 骨架。

报告正文（机制说明、结论）必须人来写或由模型补写，本脚本只负责
把「题干 / 代码块 / 图片 / 占位说明」按固定结构铺好，省掉重复劳动。

用法：
    python build_report.py 蓝图.json 报告.md --title "数据库实验四" --name 刘浩洋 --sid 24040021022

蓝图里每条 task 可带的额外字段：
    "section": "三、实验内容一：实体完整性（2.1，5 题）"   // 归属章节，变了就开新章
    "code":    "..."      // 报告里要展示的代码（与 input 分开，input 常含幂等守卫）
    "lang":    "sql"
    "note":    "占位说明"  // 留空则写 TODO 提示

图片引用用相对路径 <outdir>/<file>.png，并自动检查文件是否存在，
缺失的写成「【缺图】」注释，便于交付前一眼看出漏了哪几张。
"""
import io
import json
import os
import sys


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    bp_path, out_md = sys.argv[1], sys.argv[2]

    def arg(flag, default=''):
        return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else default

    with io.open(bp_path, encoding='utf-8') as f:
        bp = json.load(f)

    base = os.path.dirname(os.path.abspath(bp_path))
    outdir = bp.get('outdir', '截图')
    tasks = bp.get('tasks', [])

    L = []
    L.append('<h1 align="center">%s</h1>\n' % arg('--title', '实验报告'))
    meta = []
    if arg('--name'):
        meta.append('**姓名**：%s' % arg('--name'))
    if arg('--sid'):
        meta.append('**学号**：%s' % arg('--sid'))
    if arg('--date'):
        meta.append('**日期**：%s' % arg('--date'))
    if meta:
        L.append('　　'.join(meta) + '\n')
    L.append('---\n')
    L.append('## 一、实验目的\n\nTODO：列 3–6 条\n')
    L.append('---\n')
    L.append('## 二、实验环境\n\nTODO：系统 / 软件版本 / 数据来源 / 是否备份\n')
    L.append('---\n')

    cur_section = None
    n = 0
    for i, t in enumerate(tasks, 1):
        # 没写 section 的任务归到默认章节，避免它们直接挂在「实验环境」下面
        sec = t.get('section') or arg('--default-section', '三、实验内容')
        if sec != cur_section:
            cur_section = sec
            L.append('## %s\n' % sec)

        n += 1
        title = t.get('desc') or t.get('file') or ('任务 %d' % i)
        L.append('### %s\n' % title)

        code = t.get('code') or t.get('input', '')
        if code.strip():
            L.append('```%s\n%s\n```\n' % (t.get('lang') or 'sql', code.strip()))

        rel = '%s/%s.png' % (outdir, t.get('file', ''))
        if os.path.exists(os.path.join(base, rel)):
            L.append('![图%d %s](<%s>)\n' % (n, title, rel))
        else:
            L.append('<!-- 缺图：%s -->\n' % rel)

        L.append((t.get('note') or 'TODO：说明这段代码做了什么、结果说明了什么') + '\n')

    L.append('---\n')
    L.append('## %s\n\nTODO：\n' % arg('--thoughts-title', '问题与体会'))

    d = os.path.dirname(os.path.abspath(out_md))
    if not os.path.isdir(d):
        os.makedirs(d)
    with io.open(out_md, 'w', encoding='utf-8') as f:
        f.write('\n'.join(L))
    print('已生成 %s（%d 个任务）' % (out_md, n))


if __name__ == '__main__':
    main()
