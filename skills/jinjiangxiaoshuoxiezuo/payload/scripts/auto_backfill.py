#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
晋江章节自动回填脚本 auto_backfill.py

功能：章节写完 -> 解析关键句 -> 测算量化硬指标 -> 回填大纲
  - 进度看板（字数 / 状态 / 章末钩子）
  - 悬念线追踪表（埋设的伏笔）
  - 章节摘要记录区（量化指标 / 实际情绪曲线 / 段评诱饵）

指标均为确定性启发式，任何人按同样方法都能复现（阈值见 quality-checklist.md）。
晋江阈值：字数 3000-5000 / 对话占比 20%-40% / AI腔密度 <=2 每千字 /
          结尾钩子 >=1 / 张力峰值 60%-88% / 情绪拐点 >=3

用法：
  python scripts/auto_backfill.py <章节文件>
  python scripts/auto_backfill.py --all <目录>
"""

import re
import sys
from pathlib import Path

# ---------- 编码兼容（Windows 控制台） ----------
if sys.platform == 'win32':
    import io
    if hasattr(sys.stdout, 'buffer'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    if hasattr(sys.stderr, 'buffer'):
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')


# ===================== 基础解析 =====================
def count_chinese_words(text: str) -> int:
    text = re.sub(r'#{1,6}\s*', '', text)
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    text = re.sub(r'~~(.*?)~~', r'\1', text)
    text = re.sub(r'`(.*?)`', r'\1', text)
    text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
    return len(re.findall(r'[\u4e00-\u9fff]', text))


def is_chapter_title(line: str) -> bool:
    s = line.lstrip()
    if not s.startswith('#'):
        return False
    text = s.lstrip('#').strip().lower()
    if not text:
        return False
    keywords = ['章', '楔子', '序', '引子', '终章', '尾声', '番外',
                '卷', '回', '部', '节', 'episode', 'chapter',
                'prologue', 'epilogue']
    return any(k in text for k in keywords)


def extract_body(path: Path):
    """提取正文：跳过 frontmatter 与一级标题，返回 (正文, 章节标题)"""
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()
    lines = content.split('\n')
    idx = 0
    if lines and lines[0].strip() == '---':
        for j in range(1, len(lines)):
            if lines[j].strip() == '---':
                idx = j + 1
                break
    start = idx
    title = ''
    for i in range(idx, len(lines)):
        if is_chapter_title(lines[i]):
            start = i + 1
            if not title:
                title = lines[i].lstrip('#').strip()
            break
    return '\n'.join(lines[start:]), title


def strip_label(title: str, label: str) -> str:
    """去掉标题中重复的文件名标签前缀（如 第01章_测试.md 与 # 第01章：xxx）"""
    if not title or not label:
        return title or ''
    if title.startswith(label):
        return title[len(label):].lstrip('：: ')
    return title


def parse_chapter_label(filename: str):
    stem = Path(filename).stem
    m = re.search(r'第\s*(\d+)\s*章', stem)
    if m:
        return f'第{m.group(1)}章', int(m.group(1))
    return stem, None


def split_sentences(text: str):
    parts = re.split(r'[。！？!?\n…]+', text)
    return [p.strip() for p in parts if p.strip()]


# ===================== 词典 =====================
AI_WORDS = ["此外", "值得注意的是", "值得一提的是", "毋庸置疑", "众所周知", "总而言之",
            "综上所述", "不可否认", "在一定程度上", "从某种意义", "换言之", "事实上",
            "究其原因", "由此可见", "总的来说", "诚然", "固然", "实则", "简而言之",
            "无庸置疑", "毋容置疑", "话说回来", "平心而论", "首先", "其次", "总之"]
FOUR_CHAR = ["璀璨夺目", "绚烂无比", "美不胜收", "熠熠生辉", "至关重要", "不可或缺",
             "淋漓尽致", "行云流水", "浑然天成", "恰如其分", "不言而喻", "显而易见",
             "水到渠成", "顺理成章", "叹为观止", "无与伦比", "赏心悦目", "心旷神怡",
             "栩栩如生", "惟妙惟肖", "出类拔萃", "鹤立鸡群", "独树一帜", "别具一格",
             "意味深长", "耐人寻味", "发人深省", "刻骨铭心", "惊心动魄", "扣人心弦",
             "荡气回肠", "感人至深", "璀璨", "瑰丽", "绚烂"]
HOOK_PATTERNS = {
    'A 信息差': ["却不知道", "而他不知道", "而她不知道", "殊不知", "没人知道", "还不知道",
               "并不知道", "却不知", "他不知道", "她不知道", "谁也不知道"],
    'B 危机逼近': ["门被推开", "脚步声", "手机响起", "短信", "倒计时", "逼近",
                "阴影笼罩", "身后传来", "电话响起", "敲门声", "危险正在", "危机",
                "黑影", "门铃", "刹车声", "来不及了", "晚了"],
    'C 关系转折': ["原来", "竟是", "发现他", "发现她", "在一起", "分手", "离婚",
                "告白", "决裂", "背叛", "反转", "身份曝光", "真实身份", "竟然是", "竟为",
                "第一次叫", "忽然叫"],
    'D 心动暴击': ["心跳", "耳根", "发烫", "指尖", "停顿", "停了半秒", "别开眼",
                "喉结", "睫毛", "呼吸一滞", "怔住", "愣住", "红了脸", "收回去",
                "没有躲", "不敢看"],
}
PEAK_CUES = ["突然", "竟", "竟然", "没想到", "终于", "一巴掌", "跪下", "打脸",
             "揭穿", "暴露", "真相", "决裂", "反转", "崩塌", "崩溃", "轰", "砰",
             "啪", "猛地", "当众", "撕开", "摊牌", "亮出", "一把", "当场",
             "心跳", "呼吸一滞", "愣住", "怔住", "红了眼眶", "声音哑"]
TURN_CUES = ["却", "可是", "但", "然而", "没想到", "突然", "终于", "原来", "竟",
             "猛地", "瞬间", "一下子", "直到", "偏偏", "反倒", "谁知", "竟是",
             "只是", "不过", "本以为", "以为"]
BAIT_CUES = ["该不该", "要不要", "如果换作你", "你站谁", "谁对谁错", "他到底",
             "到底是谁", "真相是", "你觉得", "究竟是", "换作是你", "你会怎么选",
             "你支持谁", "该怎么选", "值不值", "站哪边", "是不是", "怎么会"]
FORESHADOW_CUES = ["那件事", "总有一天", "迟早", "埋下", "一颗种子", "还没结束",
                   "这只是开始", "以后你会知道", "记住这句话", "终究", "报应", "秘密",
                   "不为人知", "另有隐情", "背后", "蹊跷", "伏笔", "留了一手"]


def count_dialogue_chars(body: str) -> int:
    total = 0
    patterns = [r'“([^”]*)”', r'‘([^’]*)’', r'「([^」]*)」', r'『([^』]*)』', r'"([^"]*)"']
    for pat in patterns:
        for m in re.findall(pat, body):
            total += count_chinese_words(m)
    return total


def compute_metrics(body: str):
    wc = count_chinese_words(body)
    dia = count_dialogue_chars(body)
    dia_pct = round(dia / wc * 100) if wc else 0
    ai_count = sum(body.count(w) for w in AI_WORDS) + sum(body.count(w) for w in FOUR_CHAR)
    ai_density = round(ai_count / (wc / 1000), 1) if wc else 0.0

    sentences = split_sentences(body)

    # 结尾钩子：最后 500 字（晋江章节更长）
    last = body[-500:]
    last_sents = split_sentences(last)
    hook_type = None
    hook_sent = None
    for t, cues in HOOK_PATTERNS.items():
        for s in last_sents:
            if any(c in s for c in cues):
                hook_type, hook_sent = t, s
                break
        if hook_type:
            break

    # 张力峰值位置（取最靠后的峰值句）
    best_pos = None
    for s in sentences:
        if any(c in s for c in PEAK_CUES):
            pos = body.find(s)
            if best_pos is None or pos > best_pos:
                best_pos = pos
    peak_pct = round(best_pos / len(body) * 100) if (best_pos is not None and body) else None

    # 情绪拐点
    turns = sum(1 for s in sentences if any(c in s[:8] for c in TURN_CUES))

    # 段评诱饵
    bait = None
    for s in sentences:
        if any(c in s for c in BAIT_CUES):
            bait = s
            break

    # 伏笔
    foreshadows = []
    seen = set()
    for s in sentences:
        if any(c in s for c in FORESHADOW_CUES):
            if s not in seen:
                seen.add(s)
                foreshadows.append(s)

    return {
        'wc': wc, 'dia_pct': dia_pct, 'ai_density': ai_density,
        'hook_type': hook_type, 'hook_sent': hook_sent,
        'peak_pct': peak_pct, 'turns': turns,
        'bait': bait, 'foreshadows': foreshadows,
    }


def verdict(m: dict):
    checks = {
        '字数': 3000 <= m['wc'] <= 5000,
        '对话占比': 20 <= m['dia_pct'] <= 40,
        'AI腔密度': m['ai_density'] <= 2,
        '结尾钩子': m['hook_type'] is not None,
        '张力峰值位置': m['peak_pct'] is not None and 60 <= m['peak_pct'] <= 88,
        '情绪拐点': m['turns'] >= 3,
    }
    all_pass = all(checks.values())
    return checks, ('✅ 可交付' if all_pass else '⚠️ 需修改后复测')


# ===================== 大纲回填 =====================
def _row_cells(line: str):
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|'):
        s = s[:-1]
    return [c.strip() for c in s.split('|')]


def _build_row(cells):
    return '| ' + ' | '.join(cells) + ' |'


def update_kanban(text: str, label: str, ch_num, wc: int, status: str, hook: str):
    lines = text.split('\n')
    header_idx = None
    for i, ln in enumerate(lines):
        if '章末钩子' in ln and ln.strip().startswith('|'):
            header_idx = i
            break
    if header_idx is None:
        for i, ln in enumerate(lines):
            if ('核心事件' in ln or '催更点' in ln) and ln.strip().startswith('|'):
                header_idx = i
                break
    if header_idx is None:
        return text
    table_end = header_idx + 1
    while table_end < len(lines) and lines[table_end].strip().startswith('|'):
        table_end += 1
    found_i = None
    for i in range(header_idx + 2, table_end):
        cells = _row_cells(lines[i])
        if not cells:
            continue
        c0 = cells[0]
        if ch_num is not None:
            if re.search(r'第\s*0*' + str(ch_num) + r'\s*章', c0):
                found_i = i
                break
        elif c0.strip() == label:
            found_i = i
            break
    hook_trunc = (hook[:28] + '…') if hook and len(hook) > 29 else (hook or '')
    if found_i is not None:
        cells = _row_cells(lines[found_i])
        while len(cells) < 7:
            cells.append('')
        cells[4] = status
        cells[5] = str(wc)
        cells[6] = hook_trunc
        lines[found_i] = _build_row(cells)
        return '\n'.join(lines)
    new_cells = [label, '', '', '', status, str(wc), hook_trunc]
    lines.insert(table_end, _build_row(new_cells))
    return '\n'.join(lines)


def build_summary_block(label, ch_title, m, verdict_str):
    ch_title = strip_label(ch_title, label)
    hook_disp = f"{m['hook_type']} —— {m['hook_sent']}" if m['hook_type'] else '⚠️ 未检测到明确钩子'
    if m['peak_pct'] is None:
        pos_disp = '未检测到明显峰值句，请人工确认'
    elif 60 <= m['peak_pct'] <= 88:
        pos_disp = f"{m['peak_pct']}%（✓ 位置合适）"
    elif m['peak_pct'] < 60:
        pos_disp = f"{m['peak_pct']}%（⚠️ 偏早，后半段易泄气）"
    else:
        pos_disp = f"{m['peak_pct']}%（⚠️ 偏晚，读者易弃）"
    emoji = '😔→😳→💓→😱（估算）' if m['turns'] >= 3 else '⚠️ 拐点不足，建议加起伏'
    bait = m['bait'] if m['bait'] else '【未检测到明显诱饵句，建议补充留白/信息差】'
    return (
        f"### {label}：{ch_title}\n"
        f"**摘要**：[待人工补 100-200 字]\n"
        f"**正文字数**：{m['wc']} 字\n"
        f"**对话占比**：{m['dia_pct']}%\n"
        f"**AI 腔密度**：{m['ai_density']} 个/千字\n"
        f"**章末钩子**：{hook_disp}\n"
        f"**张力峰值位置**：{pos_disp}\n"
        f"**情绪拐点次数**：{m['turns']} 次\n"
        f"**实际情绪曲线**：{emoji}\n"
        f"**段评诱饵**：{bait}\n"
        f"**一致性新增事实**：[待人工补]\n"
    )


def upsert_summary(text: str, label: str, ch_num, ch_title: str, m: dict, verdict_str: str):
    block = build_summary_block(label, ch_title, m, verdict_str)
    lines = text.split('\n')
    start = None
    for i, ln in enumerate(lines):
        if ln.startswith('### '):
            head = ln[4:].strip()
            if ch_num is not None:
                if re.search(r'第\s*0*' + str(ch_num) + r'\s*章', head):
                    start = i
                    break
            elif head == label or head.startswith(label):
                start = i
                break
    if start is not None:
        end = start + 1
        while end < len(lines) and not lines[end].startswith('### '):
            end += 1
        lines[start:end] = block.split('\n')
        return '\n'.join(lines)
    if lines and lines[-1].strip():
        lines.append('')
    lines.append(block)
    return '\n'.join(lines)


def append_foreshadow(text: str, label: str, ch_num, foreshadows):
    if not foreshadows:
        return text
    lines = text.split('\n')
    header_idx = None
    for i, ln in enumerate(lines):
        if ('悬念/伏笔内容' in ln or '编号' in ln) and ln.strip().startswith('|'):
            if '悬念/伏笔内容' in ln:
                header_idx = i
                break
    if header_idx is None:
        return text
    table_end = header_idx + 1
    while table_end < len(lines) and lines[table_end].strip().startswith('|'):
        table_end += 1
    existing = set()
    for i in range(header_idx + 2, table_end):
        cells = _row_cells(lines[i])
        if len(cells) >= 3:
            existing.add((cells[2], cells[1]))
    ch_label = label if ch_num is None else f'第{ch_num}章'
    new_rows = []
    for s in foreshadows:
        snippet = s[:30]
        if (ch_label, snippet) in existing:
            continue
        new_rows.append(_build_row([str(len(existing) + 1), snippet, ch_label, '待定', '待定', '🚧埋设']))
        existing.add((ch_label, snippet))
    if not new_rows:
        return text
    lines[table_end:table_end] = new_rows
    return '\n'.join(lines)


def apply_backfill(text, label, ch_num, title, m, v):
    text = update_kanban(text, label, ch_num, m['wc'], v, m['hook_sent'] or '')
    text = upsert_summary(text, label, ch_num, title, m, v)
    text = append_foreshadow(text, label, ch_num, m['foreshadows'])
    return text


# ===================== 流程 =====================
def _file_has_chapter_title(path: Path) -> bool:
    try:
        with open(path, 'r', encoding='utf-8') as f:
            head = []
            for i, line in enumerate(f):
                if i >= 15:
                    break
                head.append(line)
    except Exception:
        return False
    start = 0
    if head and head[0].strip() == '---':
        for j in range(1, len(head)):
            if head[j].strip() == '---':
                start = j + 1
                break
    return any(is_chapter_title(line) for line in head[start:])


def process_chapter(chapter_path: Path):
    body, title = extract_body(chapter_path)
    m = compute_metrics(body)
    checks, v = verdict(m)
    label, ch_num = parse_chapter_label(chapter_path.name)
    return m, checks, v, label, ch_num, title


def print_report(f, m, checks, v, label, title):
    disp_title = strip_label(title, label)
    print('\n' + '=' * 60)
    print(f'{label}：{disp_title}  ({f.name})')
    print('=' * 60)
    rows = [
        ('正文字数', f"{m['wc']} 字（合格 3000-5000）", checks['字数']),
        ('对话占比', f"{m['dia_pct']}%（合格 20%-40%）", checks['对话占比']),
        ('AI 腔密度', f"{m['ai_density']} 个/千字（合格 ≤2）", checks['AI腔密度']),
        ('结尾钩子', m['hook_type'] or '⚠️ 无', checks['结尾钩子']),
        ('张力峰值位置', (f"{m['peak_pct']}%" if m['peak_pct'] is not None else '⚠️ 未检测'), checks['张力峰值位置']),
        ('情绪拐点', f"{m['turns']} 次（合格 ≥3）", checks['情绪拐点']),
    ]
    for name, val, ok in rows:
        icon = '✅' if ok else '❌'
        print(f'  {icon} {name}: {val}')
    if m['hook_sent']:
        print(f'   钩子句: {m["hook_sent"][:40]}')
    if m['bait']:
        print(f'   诱饵句: {m["bait"][:40]}')
    if m['foreshadows']:
        print(f'   伏笔抽取: {len(m["foreshadows"])} 条，首条：{m["foreshadows"][0][:30]}…')
    print(f'  -> 综合判定: {v}')
    print('  ⚠️ 自动指标仅为客观门槛，人工勾选项与合规三关另行核对。')


def main():
    if len(sys.argv) < 2:
        print('用法: python auto_backfill.py <章节文件>')
        print('      python auto_backfill.py --all <目录>')
        return

    if sys.argv[1] == '--all':
        if len(sys.argv) < 3:
            print('错误: --all 需要目录路径')
            return
        directory = Path(sys.argv[2])
        if not directory.exists():
            print(f'错误: 目录不存在 - {directory}')
            return
        chapter_files = [f for f in sorted(directory.glob('*.md')) if _file_has_chapter_title(f)]
        if not chapter_files:
            print('未找到章节文件')
            return
        outline = directory / '00-大纲.md'
        text = outline.read_text(encoding='utf-8') if outline.exists() else ''
        if not outline.exists():
            print(f'⚠️ 未找到 {outline}，仅输出报告不回填')
        for f in chapter_files:
            m, checks, v, label, ch_num, title = process_chapter(f)
            text = apply_backfill(text, label, ch_num, title, m, v)
            print_report(f, m, checks, v, label, title)
        if outline.exists():
            outline.write_text(text, encoding='utf-8')
            print(f'\n✅ 已回填 {outline}（{len(chapter_files)} 章）')
    else:
        f = Path(sys.argv[1])
        if not f.exists():
            print(f'错误: 文件不存在 - {f}')
            return
        outline = f.parent / '00-大纲.md'
        text = outline.read_text(encoding='utf-8') if outline.exists() else ''
        if not outline.exists():
            print(f'⚠️ 未找到 {outline}，仅输出报告不回填')
        m, checks, v, label, ch_num, title = process_chapter(f)
        text = apply_backfill(text, label, ch_num, title, m, v)
        print_report(f, m, checks, v, label, title)
        if outline.exists():
            outline.write_text(text, encoding='utf-8')
            print(f'\n✅ 已回填 {outline}')


if __name__ == '__main__':
    main()
