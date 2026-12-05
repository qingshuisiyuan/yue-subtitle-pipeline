# -*- coding: utf-8 -*-
"""P1: 疑点清单按批切分。用法: python split_suspicion.py <tag> <批数>
每个 agent 只读 疑点_partN.md（本批行号），不再读 95KB 全量清单。
"""
import os, re, sys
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
tag, n = sys.argv[1], int(sys.argv[2])
d = os.path.join(WORK, tag)
src = os.path.join(d, '疑点清单.md')
sections, cur = [], None
for ln in open(src, encoding='utf-8'):
    if ln.startswith('## '):
        cur = [ln.strip(), []]; sections.append(cur); continue
    m = re.match(r'^\|\s*(\d+)\s*\|', ln)
    if m and cur: cur[1].append((int(m.group(1)), ln.rstrip('\n')))
for k in range(1, n+1):
    txt = open(os.path.join(d, f'dispatch_{k:02d}.txt'), encoding='utf-8').read()
    m = re.search(r'本组行号：\n([^\n]+)', txt)
    ids = set(int(x) for x in m.group(1).split()) if m else set()
    out = [f'# {tag} 疑点摘录 第{k}/{n}批（仅本批行号，禁止读全量疑点清单）', '']
    total = 0
    for title, rows in sections:
        sel = [ln for i, ln in rows if i in ids]
        if not sel: continue
        total += len(sel)
        out += [title, ''] + sel + ['']
    p = os.path.join(d, f'疑点_part{k}.md')
    open(p, 'w', encoding='utf-8').write('\n'.join(out))
    print(f'{k}: {len(ids)} 行 / {total} 条疑点 -> 疑点_part{k}.md')
