# -*- coding: utf-8 -*-
"""通用 fix0 生成: python make_fix0.py <tag>（skip 区间从 skip.txt 读，每行如 24-69 或 66,67）"""
import json, os, re, sys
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
tag = sys.argv[1]; d = os.path.join(WORK, tag)
L = json.load(open(os.path.join(d,'lines.json'), encoding='utf-8'))
seen = {int(x) for x in open(os.path.join(d,'look_lines.txt'), encoding='utf-8').read().split()}
blank = {x['i'] for x in L if x['i'] not in seen}
sp = os.path.join(d,'skip.txt')
if os.path.isfile(sp):
    for tok in open(sp, encoding='utf-8').read().replace(',',' ').split():
        if '-' in tok:
            a,b = tok.split('-'); blank.update(range(int(a),int(b)+1))
        elif tok.isdigit(): blank.add(int(tok))
have = {x['i'] for x in L}
blank = sorted(i for i in blank if i in have)
with open(os.path.join(d,'fix0.py'),'w',encoding='utf-8') as f:
    f.write('# -*- coding: utf-8 -*-\n# 非对白/置空段（skip.txt + look_lines 外行）\nMAP = {\n')
    for i in blank: f.write(f'    {i}: ("", ""),\n')
    f.write('}\n')
print(f'fix0.py 置空 {len(blank)} 行: {blank[:12]}…{blank[-8:]}')
