# -*- coding: utf-8 -*-
"""等待抄字 agent 落盘完成：python wait_truth.py <tag> <超时秒>"""
import os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
D = os.path.join(ROOT, '港剧工作区', sys.argv[1])
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 540
ids = [int(x) for x in open(os.path.join(D, 'look_lines.txt'), encoding='utf-8').read().split()]
deadline = time.time() + limit
while True:
    got = set()
    for k in range(1, 5):
        p = os.path.join(D, f'truth_part{k}.md')
        if not os.path.isfile(p): continue
        for ln in open(p, encoding='utf-8'):
            if ln.startswith('#') and '|' in ln:
                try: got.add(int(ln[1:ln.index('|')]))
                except ValueError: pass
    missing = [i for i in ids if i not in got]
    print(f'{time.strftime("%H:%M:%S")} 已抄 {len(got)}/{len(ids)} 缺 {len(missing)}', flush=True)
    if not missing:
        print('TRUTH COMPLETE', flush=True); break
    if time.time() > deadline:
        print(f'TIMEOUT 缺前20: {missing[:20]}', flush=True); break
    time.sleep(20)
