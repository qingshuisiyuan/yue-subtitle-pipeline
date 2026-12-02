# -*- coding: utf-8 -*-
"""等待判稿 agent 落盘完成：python wait_fix.py <tag> <超时秒>"""
import ast, os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
D = os.path.join(ROOT, '港剧工作区', sys.argv[1])
want = [190, 190, 190, 153]
deadline = time.time() + int(sys.argv[2]) if len(sys.argv) > 2 else time.time() + 600
while True:
    counts = []
    for k, target in enumerate(want, 1):
        p = os.path.join(D, f'fix{k}.py')
        try:
            tree = ast.parse(open(p, encoding='utf-8').read())
            n = 0
            for node in tree.body:
                if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'MAP' for t in node.targets):
                    n = len(node.value.keys)
            counts.append(n)
        except Exception:
            counts.append(0)
    print(f'{time.strftime("%H:%M:%S")} fix 行数 {counts} / 目标 {want}', flush=True)
    if counts == want:
        print('FIX COMPLETE', flush=True); break
    if time.time() > deadline:
        print('TIMEOUT', flush=True); break
    time.sleep(20)
