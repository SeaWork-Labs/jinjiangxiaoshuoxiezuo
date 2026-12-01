#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
晋江章节字数与基础指标检查脚本 check_chapter.py

合格区间（晋江）：
  - 正文字数 3000-5000（最佳 3500-4500）
  - 对话占比 20%-40%
低于 3000 需扩充（优先扩心理层次与关系互动），高于 5000 需拆分或精简。

用法：
  python scripts/check_chapter.py <章节文件>
  python scripts/check_chapter.py --all <目录>
"""

import re
import sys
from pathlib import Path

# 控制台编码由 auto_backfill 统一处理（win32），此处不重复包裹，
# 否则二次 TextIOWrapper 会在 GC 时关闭底层 buffer，导致 stdout 失效。
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))

from auto_backfill import (extract_body, parse_chapter_label,  # noqa: E402
                           count_dialogue_chars, count_chinese_words,
                           _file_has_chapter_title, strip_label)
from pathlib import Path  # noqa: E402


def check(path: Path):
    body, title = extract_body(path)
    wc = count_chinese_words(body)
    dia = count_dialogue_chars(body)
    dia_pct = round(dia / wc * 100) if wc else 0
    label, _ = parse_chapter_label(path.name)

    if 3500 <= wc <= 4500:
        wc_flag, wc_tip = '✅ 最佳区间', ''
    elif 3000 <= wc < 3500:
        wc_flag, wc_tip = '⚠️ 合格但偏少', '建议按 content-expansion.md 优先级扩写（心理层次 > 关系互动 > 方法展示）'
    elif 4500 < wc <= 5000:
        wc_flag, wc_tip = '⚠️ 合格但偏多', '如非必要可精简，或拆分为两章（拆章需同步调整钩子结构）'
    elif wc < 3000:
        wc_flag, wc_tip = '❌ 不合格', f'缺 {3000 - wc} 字，需扩充'
    else:
        wc_flag, wc_tip = '❌ 不合格', f'超 {wc - 5000} 字，需精简（先删解释型对话与重复内心独白）'

    if 20 <= dia_pct <= 40:
        dia_flag, dia_tip = '✅', ''
    elif dia_pct < 20:
        dia_flag, dia_tip = '⚠️', '偏闷，纯叙述过多，晋江读者会觉得没有互动'
    else:
        dia_flag, dia_tip = '⚠️', '对话灌水，节奏拖沓'

    print(f'{label}：{strip_label(title, label)}  ({path.name})')
    print(f'  正文字数：{wc} 字  {wc_flag}')
    if wc_tip:
        print(f'    → {wc_tip}')
    print(f'  对话占比：{dia_pct}%  {dia_flag}')
    if dia_tip:
        print(f'    → {dia_tip}')
    print()


def main():
    if len(sys.argv) < 2:
        print('用法: python check_chapter.py <章节文件>')
        print('      python check_chapter.py --all <目录>')
        return

    if sys.argv[1] == '--all':
        if len(sys.argv) < 3:
            print('错误: --all 需要目录路径')
            return
        d = Path(sys.argv[2])
        files = [f for f in sorted(d.glob('*.md')) if _file_has_chapter_title(f)]
        if not files:
            print('未找到章节文件')
            return
        for f in files:
            check(f)
    else:
        f = Path(sys.argv[1])
        if not f.exists():
            print(f'错误: 文件不存在 - {f}')
            return
        check(f)


if __name__ == '__main__':
    main()
