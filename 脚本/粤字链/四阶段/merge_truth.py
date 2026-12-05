# -*- coding: utf-8 -*-
"""通用抄字账本合并: python merge_truth.py <tag> [批数=4]"""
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
tag = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv)>2 else 4
d = os.path.join(WORK, tag)
truth = {}
for k in range(1, n+1):
    p = os.path.join(d, f'truth_part{k}.md')
    if not os.path.isfile(p): print('缺', os.path.basename(p)); continue
    for ln in open(p, encoding='utf-8'):
        m = re.match(r'#(\d+)\|(.*)', ln.strip())
        if m: truth[int(m.group(1))] = m.group(2).strip()
ids = [int(x) for x in open(os.path.join(d,'look_lines.txt'), encoding='utf-8').read().split()]
missing = [i for i in ids if i not in truth]; extra = sorted(set(truth)-set(ids))
with open(os.path.join(d,'画面真值.md'),'w',encoding='utf-8') as f:
    for i in sorted(truth): f.write(f'#{i}|{truth[i]}\n')
print(f'账本 {len(truth)} 行 / 应有 {len(ids)}；缺 {len(missing)} {missing[:20]}；多 {len(extra)} {extra[:20]}')
