# -*- coding: utf-8 -*-
"""P2: 通用判稿输入拆分。用法: python split_judge.py <tag> [批数=4]"""
import os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, '港剧工作区')
tag = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 4
d = os.path.join(WORK, tag)
by_i = {int(x.split('|',1)[0]): x for x in open(os.path.join(d,'judge_input.txt'),encoding='utf-8').read().splitlines() if x}
for k in range(1, n+1):
    txt = open(os.path.join(d, f'dispatch_{k:02d}.txt'), encoding='utf-8').read()
    m = re.search(r'本组行号：\n([^\n]+)', txt)
    ids = [int(x) for x in m.group(1).split()] if m else []
    chunk = [by_i[i] for i in ids if i in by_i]
    p = os.path.join(d, f'judge_part{k}.txt')
    open(p,'w',encoding='utf-8').write('\n'.join(chunk)+'\n')
    print(k, ids[0] if ids else '-', ids[-1] if ids else '-', len(chunk), '->', os.path.basename(p))
