# -*- coding: utf-8 -*-
"""P2: 通用抄字派工。用法: python dispatch.py <tag> [批数=4]
按 look_lines.txt 顺序切批并对齐 10 行/图边界，列出每批只准读的 scan 文件。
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
tag = sys.argv[1]; n = int(sys.argv[2]) if len(sys.argv) > 2 else 4
d = os.path.join(WORK, tag); A = os.path.join(d, 'audit')
ids = [int(x) for x in open(os.path.join(d, 'look_lines.txt'), encoding='utf-8').read().split()]
scans = sorted(f for f in os.listdir(A) if re.match(r'scan_\d+\.png$', f))
first = {int(s[5:9]): s for s in scans}
per = ((len(ids) + n - 1) // n + 9) // 10 * 10
for k in range(n):
    chunk = ids[k*per:(k+1)*per]
    if not chunk: continue
    files = [first[i] for j in range(0, len(chunk), 10) if (i := chunk[j]) in first]
    p = os.path.join(d, f'dispatch_{k+1:02d}.txt')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(f'# {tag} 抄字派工 {k+1}/{n}：行 {chunk[0]}–{chunk[-1]}（{len(chunk)} 行）\n\n')
        f.write(f'只准 ViewImage 下列 scan 文件（预算 {len(files)+2} 张封顶）：\n' + '\n'.join(files) + '\n\n')
        f.write('本组行号：\n' + ' '.join(map(str, chunk)) + '\n\n')
        f.write(f'输出：港剧工作区/{tag}/truth_part{k+1}.md（每行 `#行号|画面原文（繁体照抄）`）\n')
    print(f'{k+1}: {chunk[0]}-{chunk[-1]} {len(chunk)}行 / {len(files)}图 -> dispatch_{k+1:02d}.txt')
