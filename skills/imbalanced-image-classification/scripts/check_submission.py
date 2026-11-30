#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
提交文件校验器。

用法:
    python check_submission.py submission.csv
    python check_submission.py submission.csv --test-dir ./test_images
    python check_submission.py submission.csv --test-dir ./test_images --pos-rate 0.01

退出码:
    0 = 全部通过（可能有 warning）
    1 = 存在 fatal 错误，不能提交
"""

import argparse
import csv
import os
import sys
from collections import Counter


def _init_console():
    """Windows 控制台默认 cp936，中文输出在管道/重定向下会乱码。统一到 UTF-8。"""
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


_init_console()


def read_csv_rows(path):
    """读取 csv，返回 (header, rows)，同时检测 BOM 与编码问题。"""
    with open(path, 'rb') as f:
        raw = f.read(4)
    has_bom = raw.startswith(b'\xef\xbb\xbf')

    with open(path, 'r', encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        header = next(reader, None)
        rows = [r for r in reader if any(c.strip() for c in r)]
    return header, rows, has_bom


def main():
    ap = argparse.ArgumentParser(description='校验分类比赛提交文件')
    ap.add_argument('csv_path')
    ap.add_argument('--test-dir', default=None, help='测试集图片目录，用于文件名逐一比对')
    ap.add_argument('--pos-rate', type=float, default=None, help='训练集阳性率，用于检查预测分布')
    ap.add_argument('--name-col', default='Image_name')
    ap.add_argument('--prob-col', default='Probability')
    ap.add_argument('--label-col', default='Pred_Label')
    ap.add_argument('--threshold', type=float, default=0.5)
    args = ap.parse_args()

    fatal, warn = [], []

    # ---------- 文件存在 ----------
    if not os.path.isfile(args.csv_path):
        print('[FATAL] 文件不存在: %s' % args.csv_path)
        return 1

    size_kb = os.path.getsize(args.csv_path) / 1024
    header, rows, has_bom = read_csv_rows(args.csv_path)

    print('文件: %s  (%.1f KB)' % (args.csv_path, size_kb))

    if header is None:
        print('[FATAL] 空文件，没有表头')
        return 1

    print('表头: %s' % header)
    if has_bom:
        warn.append('文件带 UTF-8 BOM（Excel 另存会产生）。多数评测能兼容，但建议去掉。')

    # ---------- 列名 ----------
    def find_col(name):
        if name in header:
            return header.index(name)
        lower = [h.strip().lower() for h in header]
        if name.lower() in lower:
            return lower.index(name.lower())
        return None

    i_name = find_col(args.name_col)
    i_prob = find_col(args.prob_col)
    i_lab = find_col(args.label_col)

    if i_name is None:
        fatal.append('缺少列: %s（实际表头: %s）' % (args.name_col, header))
    if i_prob is None:
        fatal.append('缺少列: %s' % args.prob_col)
    if fatal:
        for m in fatal:
            print('[FATAL] ' + m)
        return 1

    if i_lab is None:
        warn.append('缺少列 %s。若赛题要求提交该列，需补上。' % args.label_col)

    extra = [h for i, h in enumerate(header) if i not in (i_name, i_prob, i_lab)]
    if extra:
        warn.append('存在多余列: %s。多余列一般不扣分，但确认赛题没有列数限制。' % extra)

    print('数据行数: %d' % len(rows))
    if not rows:
        print('[FATAL] 没有数据行')
        return 1

    # ---------- 逐行解析 ----------
    names, probs = [], []
    bad_prob = []
    label_mismatch = 0
    for n, r in enumerate(rows, start=2):
        if len(r) <= max(i_name, i_prob):
            fatal.append('第 %d 行列数不足' % n)
            continue
        name = r[i_name].strip()
        raw_p = r[i_prob].strip()

        names.append(name)
        try:
            p = float(raw_p)
        except ValueError:
            bad_prob.append((n, raw_p))
            continue

        if p != p:                       # NaN
            bad_prob.append((n, 'NaN'))
            continue
        if p in (float('inf'), float('-inf')):
            bad_prob.append((n, 'inf'))
            continue
        if p < 0 or p > 1:
            bad_prob.append((n, raw_p))
            continue
        probs.append(p)

        if i_lab is not None and len(r) > i_lab:
            try:
                lab = int(float(r[i_lab].strip()))
                if lab != int(p >= args.threshold):
                    label_mismatch += 1
            except ValueError:
                pass

    if bad_prob:
        fatal.append('%d 个概率值非法（须为 [0,1] 内的有限数），前 3 个: %s'
                     % (len(bad_prob), bad_prob[:3]))
    if not probs:
        for m in fatal:
            print('[FATAL] ' + m)
        return 1

    # ---------- 重复 ----------
    dup = [k for k, v in Counter(names).items() if v > 1]
    if dup:
        fatal.append('存在 %d 个重复的文件名，例如: %s' % (len(dup), dup[:3]))

    # ---------- 文件名与测试集比对 ----------
    if args.test_dir:
        if not os.path.isdir(args.test_dir):
            warn.append('--test-dir 不存在: %s，跳过比对' % args.test_dir)
        else:
            on_disk = set()
            for f in os.listdir(args.test_dir):
                if os.path.isfile(os.path.join(args.test_dir, f)):
                    on_disk.add(f)
            got = set(names)
            missing = sorted(on_disk - got)      # 磁盘有、csv 没
            unknown = sorted(got - on_disk)      # csv 有、磁盘没
            if missing:
                fatal.append('测试集有 %d 张图未出现在 csv 中，例如: %s'
                             % (len(missing), missing[:3]))
            if unknown:
                fatal.append('csv 中有 %d 个文件名在测试集目录里找不到，例如: %s'
                             % (len(unknown), unknown[:3]))
            if not missing and not unknown:
                print('文件名比对: 与测试集 %d 张一一对应 ✓' % len(on_disk))

    # ---------- 分布检查 ----------
    probs_sorted = sorted(probs)
    n = len(probs_sorted)

    def q(x):
        return probs_sorted[min(n - 1, int(x * n))]

    uniq = len(set(probs))
    pos_pred = sum(1 for p in probs if p >= args.threshold) / n

    print('\n--- 概率分布 ---')
    print('  min / p25 / p50 / p75 / max : %.6f / %.6f / %.6f / %.6f / %.6f'
          % (probs_sorted[0], q(0.25), q(0.50), q(0.75), probs_sorted[-1]))
    print('  均值: %.6f' % (sum(probs) / n))
    print('  唯一值个数: %d' % uniq)
    print('  预测阳性率(阈值 %.2f): %.4f%%' % (args.threshold, pos_pred * 100))

    if n >= 500 and uniq / n < 0.02:
        fatal.append('概率只有 %d 个不同取值（占 %d 行的 %.2f%%），疑似被取整或模型未正常输出'
                     % (uniq, n, uniq / n * 100))
    if probs_sorted[-1] - probs_sorted[0] < 1e-6:
        fatal.append('所有概率几乎相同，模型可能没有实际区分能力')

    if args.pos_rate is not None:
        ratio = (pos_pred + 1e-9) / max(args.pos_rate, 1e-9)
        print('  与训练集阳性率(%.4f)之比: %.2fx' % (args.pos_rate, ratio))
        if ratio > 10 or ratio < 0.1:
            warn.append('预测阳性率与先验相差 %.0f 倍，检查模型是否退化成常数输出' % ratio)

    if label_mismatch:
        warn.append('%d 行的 Pred_Label 与「Probability >= %.2f」不一致'
                    % (label_mismatch, args.threshold))

    # ---------- 汇总 ----------
    print('\n' + '=' * 52)
    if warn:
        for m in warn:
            print('[WARN ] ' + m)
    if fatal:
        for m in fatal:
            print('[FATAL] ' + m)
        print('=' * 52)
        print('结论: 不能提交，请先修复 fatal 项。')
        return 1

    print('[ OK  ] 所有检查通过')
    print('=' * 52)
    return 0


if __name__ == '__main__':
    sys.exit(main())
