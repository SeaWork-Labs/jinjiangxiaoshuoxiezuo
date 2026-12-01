#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
晋江产出模式脚本 set_mode.py

管理项目的「产出粒度」：粗纲 brief / 细纲 detailed / 全文 full。
三档为包含关系（full ⊃ detailed ⊃ brief）：升级累加，降级不删除。

功能：
  - 查询：盘点已有产物，报告当前模式与下一步该做什么
  - 切换：写入 meta.md 的「产出模式」字段，并在升档前做前置检查

用法：
  python scripts/set_mode.py <项目目录>                # 查询当前状态
  python scripts/set_mode.py <项目目录> brief          # 切到 A 粗纲
  python scripts/set_mode.py <项目目录> detailed       # 切到 B 细纲
  python scripts/set_mode.py <项目目录> full           # 切到 C 全文
  python scripts/set_mode.py <项目目录> full --force   # 跳过升档前置检查

别名：a/brief/粗纲  b/detailed/细纲  c/full/全文

退出码：0 正常 / 1 参数或路径错误 / 2 升档前置检查未通过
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

MODES = {
    'brief':    {'key': 'A', 'cn': '粗纲', 'desc': '卷级蓝图，不拆章（每卷 300-600 字）'},
    'detailed': {'key': 'B', 'cn': '细纲', 'desc': '粗纲 + 逐章骨架（每章 200-400 字）'},
    'full':     {'key': 'C', 'cn': '全文', 'desc': '细纲 + 逐章正文（每章 3000-5000 字）'},
}
ORDER = ['brief', 'detailed', 'full']

ALIAS = {
    'a': 'brief', 'brief': 'brief', '粗纲': 'brief', '卷级': 'brief',
    'b': 'detailed', 'detailed': 'detailed', '细纲': 'detailed', '章节': 'detailed',
    'c': 'full', 'full': 'full', '全文': 'full', '正文': 'full',
}

MODE_LINE_RE = re.compile(r'^(\s*[-*]\s*\*\*产出模式\*\*\s*[:：].*)$', re.M)
PLACEHOLDER = {'', '—', '-', '–', '待定', 'tbd', 'TBD', '[ ]'}


def resolve_mode(raw: str):
    if raw is None:
        return None
    return ALIAS.get(raw.strip().lower())


def read_meta_mode(meta: Path):
    """返回 (当前模式 key 或 None, 匹配到的整行 或 None)"""
    if not meta.exists():
        return None, None
    text = meta.read_text(encoding='utf-8')
    m = MODE_LINE_RE.search(text)
    if not m:
        return None, None
    line = m.group(1)
    found = []
    for token in re.findall(r'[A-Za-z\u4e00-\u9fff]+', line):
        mode = resolve_mode(token)
        if mode and mode not in found:
            found.append(mode)
    if len(found) == 1:
        return found[0], line
    # 0 个 = 没写；>1 个 = 模板占位符（如 "[A 粗纲 / B 细纲 / C 全文]"），均视为未设置
    return None, line


def count_chinese(text: str) -> int:
    text = re.sub(r'#{1,6}\s*', '', text)
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    text = re.sub(r'\[(.*?)\]\(.*?\)', r'\1', text)
    return len(re.findall(r'[\u4e00-\u9fff]', text))


def scan_artifacts(proj: Path) -> dict:
    """盘点项目目录已有产物（确定性启发式）"""
    a = {
        'has_meta': False,
        'outline': None,
        'outline_chars': 0,
        'volume_skeleton': False,
        'chapter_detail': False,
        'board_rows': 0,
        'board_filled': 0,
        'chapter_files': 0,
        'chapter_chars': 0,
        'has_character': False,
        'has_emotion': False,
        'has_opening': False,
        'has_tags': False,
    }
    a['has_meta'] = (proj / 'meta.md').exists()
    a['has_character'] = (proj / '01-人物档案.md').exists()
    a['has_emotion'] = (proj / '02-情绪曲线.md').exists()
    a['has_opening'] = (proj / '03-黄金开篇.md').exists()
    a['has_tags'] = (proj / '04-标签与关键词池.md').exists()

    outline = proj / '00-大纲.md'
    if outline.exists():
        a['outline'] = outline
        text = outline.read_text(encoding='utf-8')
        a['outline_chars'] = count_chinese(text)
        a['volume_skeleton'] = bool(re.search(r'卷末高潮|卷级骨架|^#+\s*\d*\.*\s*卷级', text, re.M))
        a['chapter_detail'] = bool(re.search(r'章节细纲|创作进度看板', text))
        rows = re.findall(r'^\|\s*第?\d+章[^|]*\|([^|]*)\|', text, re.M)
        a['board_rows'] = len(rows)
        a['board_filled'] = sum(1 for r in rows if r.strip() not in PLACEHOLDER)

    for f in sorted(proj.glob('*.md')):
        if re.match(r'^第\d+章', f.name):
            a['chapter_files'] += 1
            a['chapter_chars'] += count_chinese(f.read_text(encoding='utf-8'))
    return a


def check_upgrade(target: str, a: dict, cur=None):
    """升档前置检查，返回 (是否通过, [提示信息])"""
    msgs = []
    ok = True

    if target == 'detailed':
        if not a['outline']:
            ok = False
            msgs.append('缺少 00-大纲.md，先按 templates/brief-outline-template.md 出卷级骨架')
        elif not a['volume_skeleton']:
            ok = False
            msgs.append('00-大纲.md 里没有卷级骨架（缺「卷末高潮 / 卷级骨架」标记），粗纲未成型')

    elif target == 'full':
        if not a['outline']:
            ok = False
            msgs.append('缺少 00-大纲.md')
        if not a['board_filled']:
            ok = False
            msgs.append('进度看板里没有填写完成的章节细纲，不能从大纲直接跳正文')
        if not a['has_character']:
            msgs.append('提示：缺 01-人物档案.md，正文的人设与 CP 感容易漂')
        if not a['has_emotion']:
            msgs.append('提示：缺 02-情绪曲线.md（章节级），正文张力节奏无据可依')
        if not a['has_opening']:
            msgs.append('提示：缺 03-黄金开篇.md，前 3 章没有选型依据')

    if cur == 'brief' and target == 'full':
        ok = False
        msgs.insert(0, '不允许 A 粗纲直接跳 C 全文：必须先升到 B 细纲，确认逐章骨架后再落正文')

    return ok, msgs


def apply_mode(meta: Path, target: str, old_line=None) -> bool:
    if not meta.exists():
        print(f'[错误] 找不到 {meta}，请确认项目目录正确')
        return False
    text = meta.read_text(encoding='utf-8')
    m = MODES[target]
    new_line = f'- **产出模式**：{m["key"]} {m["cn"]}（{target}）— {m["desc"]}'
    if old_line:
        text = text.replace(old_line, new_line, 1)
    elif MODE_LINE_RE.search(text):
        text = MODE_LINE_RE.sub(new_line, text, count=1)
    else:
        anchor = re.search(r'^##\s*一、基础信息\s*$', text, re.M)
        if anchor:
            pos = anchor.end()
            text = text[:pos] + '\n' + new_line + text[pos:]
        else:
            text = text.rstrip() + '\n\n---\n\n## 产出模式\n\n' + new_line + '\n'
    meta.write_text(text, encoding='utf-8')
    return True


def print_status(proj: Path, cur, a: dict):
    print('=' * 62)
    print(f'项目：{proj.resolve().name}')
    if cur:
        m = MODES[cur]
        print(f'当前产出模式：{m["key"]} {m["cn"]}（{cur}）— {m["desc"]}')
    else:
        print('当前产出模式：未设置（meta.md 中没有「产出模式」字段）')
    print('=' * 62)

    print('\n[已有产物]')
    print(f'  meta.md                 {"有" if a["has_meta"] else "缺"}')
    if a['outline']:
        print(f'  00-大纲.md              {a["outline_chars"]} 字'
              f'｜卷级骨架 {"有" if a["volume_skeleton"] else "无"}'
              f'｜章节细纲区 {"有" if a["chapter_detail"] else "无"}'
              f'｜看板已填 {a["board_filled"]}/{a["board_rows"]} 章')
    else:
        print('  00-大纲.md              缺')
    print(f'  01-人物档案.md          {"有" if a["has_character"] else "缺"}')
    print(f'  02-情绪曲线.md          {"有" if a["has_emotion"] else "缺"}')
    print(f'  03-黄金开篇.md          {"有" if a["has_opening"] else "缺"}')
    print(f'  04-标签与关键词池.md    {"有" if a["has_tags"] else "缺"}')
    print(f'  正文章节                {a["chapter_files"]} 章 / 约 {a["chapter_chars"]} 字')

    print('\n[下一步建议]')
    if cur == 'brief':
        print('  · 过 A 的 4 项粗纲质检（卷末高潮具体 / 每卷主线有推进 / 字数落在分类区间）')
        print('  · 通过后：set_mode.py <目录> detailed 升档，一次出 5-10 章细纲')
    elif cur == 'detailed':
        print('  · 逐批补齐章节细纲（每批 5-10 章，批批确认）')
        print('  · 前 10 章细纲通过 B 的 5 项质检后：set_mode.py <目录> full 开始写正文')
    elif cur == 'full':
        print('  · 逐章写正文，每章跑 scripts/auto_backfill.py 回填')
        print('  · 每 5 章做一次阶段体检')
    else:
        print('  · 先选模式：set_mode.py <目录> brief|detailed|full')
        print('  · 首次开新书建议从 brief 起步，验完核心梗再升档')


def main():
    args = [a for a in sys.argv[1:]]
    force = '--force' in args
    if force:
        args.remove('--force')
    if not args:
        print(__doc__)
        return 1

    proj = Path(args[0])
    if not proj.is_dir():
        print(f'[错误] 不是目录：{proj}')
        return 1

    meta = proj / 'meta.md'
    cur, old_line = read_meta_mode(meta)
    a = scan_artifacts(proj)

    if len(args) < 2:
        print_status(proj, cur, a)
        return 0

    target = resolve_mode(args[1])
    if not target:
        print(f'[错误] 未知模式：{args[1]}（可选 brief / detailed / full）')
        return 1

    if cur == target:
        print(f'[提示] 已经是 {MODES[target]["key"]} {MODES[target]["cn"]} 模式，无需切换')
        print_status(proj, cur, a)
        return 0

    print('=' * 62)
    print(f'模式切换：{MODES[cur]["key"]} {MODES[cur]["cn"]} → {MODES[target]["key"]} {MODES[target]["cn"]}'
          if cur else f'设置产出模式：{MODES[target]["key"]} {MODES[target]["cn"]}')
    print(f'目录：{proj.resolve()}')
    print('=' * 62)

    cur_idx = ORDER.index(cur) if cur else -1
    upgrading = ORDER.index(target) > cur_idx
    if upgrading:
        ok, msgs = check_upgrade(target, a, cur)
        if msgs:
            print('\n[前置检查]')
            for m in msgs:
                mark = '·' if m.startswith('提示') else '✗'
                print(f'  {mark} {m}')
        if not ok:
            if force:
                print('\n[强制] 已用 --force 跳过前置检查，后果自负：缺细纲直接写正文极易跑偏与返工。')
            else:
                print('\n[拦截] 升档前置检查未通过，未做修改。补齐后重试，或加 --force 强制切换。')
                return 2
    elif not upgrading:
        print('\n[降级] 只读降级：已有细纲与正文一律保留，仅标注当前产出层级，后续不再深化。')
        if a['chapter_files']:
            print(f'        已有 {a["chapter_files"]} 章正文（约 {a["chapter_chars"]} 字）不会被删除。')

    if not apply_mode(meta, target, old_line):
        return 1

    print(f'\n[完成] meta.md 的「产出模式」已更新为：{MODES[target]["key"]} {MODES[target]["cn"]}')
    print('\n[切档后该做什么]')
    if target == 'brief':
        print('  · 用 templates/brief-outline-template.md 补齐卷级骨架')
        print('  · 质检 4 项全过后，再考虑升 detailed')
    elif target == 'detailed':
        print('  · 补齐 01-人物档案.md / 02-情绪曲线.md（章节级）/ 03-黄金开篇.md')
        print('  · 按 outline-template.md 第 3 节五问，一次出 5-10 章细纲，批批确认')
    else:
        print('  · 按细纲逐章写正文 3000-5000 字，每章跑 auto_backfill.py')
        print('  · 对话 / 核心冲突 / 心理描写 / 章末钩子由人主笔，保留修改稿留痕')
    return 0


if __name__ == '__main__':
    sys.exit(main())
