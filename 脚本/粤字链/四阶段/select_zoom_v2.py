# -*- coding: utf-8 -*-
"""P1: zoom 选行 v2 —— 全部 ? 行优先（上限 budget），A 类矛盾只在有余额时补。
用法: python select_zoom_v2.py <tag> [budget=30]
输出 zoom_lines.txt + zoom_plan.md（每行附入选理由）。
"""
import os, re, json, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
# --- 路径自举：脚本在任意子目录都能定位项目根，并让跨链 import 生效 ---
for _p in (
    os.path.join(ROOT, '脚本', '公共'),
    os.path.join(ROOT, '脚本', '粤字链'),
    os.path.join(ROOT, '脚本', '粤字链', '四阶段'),
    os.path.join(ROOT, '脚本', '中字链'),
    os.path.join(ROOT, '脚本', '老教育片'),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

WORK = os.path.join(ROOT, '港剧工作区')
tag = sys.argv[1]; budget = int(sys.argv[2]) if len(sys.argv) > 2 else 30
d = os.path.join(WORK, tag)
truth = {}
for ln in open(os.path.join(d, '画面真值.md'), encoding='utf-8'):
    m = re.match(r'#(\d+)\|(.*)', ln.strip())
    if m: truth[int(m.group(1))] = m.group(2).strip()
q = {i for i, t in truth.items() if '?' in t}
sev, sec = {}, False
for ln in open(os.path.join(d, '疑点清单.md'), encoding='utf-8'):
    if ln.startswith('## A 骨架矛盾全量'): sec = True; continue
    if sec and ln.startswith('## '): break
    if sec:
        m = re.match(r'^\|\s*(\d+)\s*\|\s*([^|]+)\|', ln)
        if m: sev[int(m.group(1))] = 3 if '字数不等' in m.group(2) else 2
score, why = {}, {}
for i in q: score[i] = 10; why[i] = '抄字标?（画面未看清）'
for i, s in sev.items():
    if i not in score: score[i] = s; why[i] = '骨架字面/字数矛盾'
sel = sorted(score, key=lambda i: (-score[i], i))[:budget]
sel.sort()
open(os.path.join(d, 'zoom_lines.txt'), 'w', encoding='utf-8').write(' '.join(map(str, sel)) + '\n')
plan = [f'# {tag} zoom 预算（{len(sel)}/{budget} 行）', '', f'标?总行 {len(q)}，覆盖 {len(q & set(sel))}；A 类补位 {len(set(sel) & set(sev) - q)}', '', '| 行 | 理由 | 账本 |', '|---|---|---|']
for i in sel: plan.append(f'| {i} | {why[i]} | {truth.get(i,"")} |')
open(os.path.join(d, 'zoom_plan.md'), 'w', encoding='utf-8').write('\n'.join(plan) + '\n')
print(f'?行 {len(q)} | 选中 {len(sel)}（?覆盖 {len(q & set(sel))}）-> zoom_lines.txt / zoom_plan.md')