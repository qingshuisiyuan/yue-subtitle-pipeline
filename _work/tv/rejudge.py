# -*- coding: utf-8 -*-
"""zoom 结论写回账本后，重切疑点与判稿输入（不重跑 merge_truth，避免覆盖 zoom 修正）。
用法: python rejudge.py <tag> [批数=4]
"""
import os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = sys.executable
TV = os.path.join(ROOT, '_work', 'tv')
tag = sys.argv[1]
n = sys.argv[2] if len(sys.argv) > 2 else '4'
env = dict(os.environ); env['PYTHONIOENCODING'] = 'utf-8'
cmds = [
    [os.path.join(TV, 'check_truth.py'), tag],
    [os.path.join(TV, 'split_suspicion.py'), tag, n],
    [os.path.join(TV, 'make_judge_input.py'), tag],
    [os.path.join(TV, 'split_judge.py'), tag, n],
]
for cmd in cmds:
    print('$ ' + ' '.join(str(c) for c in cmd[2:]), flush=True)
    r = subprocess.run([PY] + [str(c) for c in cmd], cwd=ROOT, capture_output=True,
                       text=True, encoding='utf-8', errors='ignore', env=env)
    print((r.stdout or '').strip()[-1500:], flush=True)
    if r.returncode:
        print((r.stderr or '')[-1000:], flush=True)
        sys.exit(r.returncode)
print('REJUDGE DONE', flush=True)
