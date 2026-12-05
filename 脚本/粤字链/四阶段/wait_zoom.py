# -*- coding: utf-8 -*-
"""等待 zoom 核对员写满结论：python wait_zoom.py <tag> <超时秒>"""
import os, sys, time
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

D = os.path.join(ROOT, '港剧工作区', sys.argv[1])
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 600
want = len(open(os.path.join(D, 'zoom_lines.txt'), encoding='utf-8').read().split())
p = os.path.join(D, 'zoom_notes.md')
deadline = time.time() + limit
while True:
    got = set()
    if os.path.isfile(p):
        for ln in open(p, encoding='utf-8'):
            if ln.startswith('#') and '|' in ln:
                try: got.add(int(ln[1:ln.index('|')]))
                except ValueError: pass
    print(f'{time.strftime("%H:%M:%S")} zoom 结论 {len(got)}/{want}', flush=True)
    if len(got) >= want:
        print('ZOOM COMPLETE', flush=True); break
    if time.time() > deadline:
        print('TIMEOUT', flush=True); break
    time.sleep(15)
