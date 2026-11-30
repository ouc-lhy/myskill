#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从飞书 / Lark 云文档页面的 HTML 中还原完整正文（Markdown）。

正文藏在 SSR JSON blob 里，形如：
  "<BLOCK_ID>":{"id":"<BLOCK_ID>","version":67,"data":{"type":"page","children":[...]}}

用法:
  python extract_feishu.py page.html out.md

坑（务必保留这些处理逻辑）:
  1. 同一块 ID 会出现多次且版本不同 —— 保留 children 最多的那一版。
  2. brace 匹配要从 m.start() 往后找 '{'，不能用 m.end()-1（否则会定位到 "data":{）。
  3. text 是分段 map，需按下标顺序拼接。
"""
import json
import re
import sys

# ---------- 修正后的提取逻辑（勿改） ----------

BLOCK_RE = re.compile(r'"([A-Za-z0-9_]{18,32})":\{"id":"\1","version":')


def _brace_end(raw, start):
    """从 raw[start] == '{' 开始做括号配对，返回闭合 '}' 之后的下标。"""
    depth = 0
    in_str = False
    esc = False
    j = start
    while j < len(raw):
        c = raw[j]
        if in_str:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    return j + 1
        j += 1
    return len(raw)


def load_blocks(raw):
    blocks = {}
    for m in BLOCK_RE.finditer(raw):
        bid = m.group(1)
        # 坑 2：必须从 m.start() 找 '{'
        start = raw.index('{', m.start())
        chunk = raw[start:_brace_end(raw, start)]
        try:
            obj = json.loads(chunk)
        except Exception:
            continue
        nd = obj.get('data') or {}
        od = blocks.get(bid)
        # 坑 1：保留 children 最多的版本
        if od is None or len(nd.get('children') or []) >= len(od.get('children') or []):
            blocks[bid] = nd
    return blocks


def text_of(data):
    """坑 3：initialAttributedTexts.text 是 {"0": "...", "1": "..."} 的分段 map。"""
    t = data.get('text') or {}
    ian = t.get('initialAttributedTexts') or {}
    tx = ian.get('text') or {}
    if isinstance(tx, dict):
        return ''.join(tx[k] for k in sorted(tx, key=lambda x: int(x) if str(x).isdigit() else 0))
    return str(tx)


HEADING = {'heading1': '#', 'heading2': '##', 'heading3': '###', 'heading4': '####'}


def render(bid, blocks, out):
    d = blocks.get(bid)
    if d is None:
        return
    t = d.get('type', '')
    tx = text_of(d).strip()

    if t in HEADING:
        if tx:
            out.append(f'\n{HEADING[t]} {tx}\n')
    elif t == 'code':
        if tx:
            lang = d.get('language') or ''
            if lang.lower() in ('plain text', 'plaintext'):
                lang = ''
            out.append(f'\n```{lang}\n{tx}\n```\n')
    elif t == 'bullet' and tx:
        out.append(f'* {tx}')
    elif t == 'ordered' and tx:
        out.append(f'1. {tx}')
    elif t == 'todo' and tx:
        out.append(f'- [ ] {tx}')
    elif t == 'quote' and tx:
        out.append(f'> {tx}')
    elif t == 'table_cell':
        out.append('| ' + tx.replace('\n', ' ') + ' |')
    elif t in ('page', 'divider', 'grid', 'grid_column', 'callout', 'view', 'table'):
        pass  # 容器，只递归 children
    elif tx:
        out.append(tx)

    for c in (d.get('children') or []):
        render(c, blocks, out)


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    src, dst = sys.argv[1], sys.argv[2]
    raw = open(src, encoding='utf-8', errors='ignore').read()
    blocks = load_blocks(raw)
    if not blocks:
        print('ERROR: 没找到任何块。请确认保存的是飞书文档页面的 HTML（含 SSR JSON）。')
        sys.exit(2)

    roots = [k for k, v in blocks.items() if v.get('type') == 'page']
    if not roots:  # 回退：parent_id 不在块集合里的，视为根
        roots = [k for k, v in blocks.items() if v.get('parent_id') not in blocks]

    out = []
    for r in roots:
        render(r, blocks, out)
    md = '\n'.join(out)
    md = re.sub(r'\n{3,}', '\n\n', md)
    open(dst, 'w', encoding='utf-8').write(md)

    root_n = len(blocks[roots[0]].get('children') or []) if roots else 0
    print(f'blocks={len(blocks)} roots={len(roots)} root_children={root_n} chars={len(md)} -> {dst}')


if __name__ == '__main__':
    main()
