# -*- coding: utf-8 -*-
"""通用行号窥探：python peek_lines.py <tag> <start> <end>"""
import json, os, sys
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

tag = sys.argv[1]; a = int(sys.argv[2]); b = int(sys.argv[3])
L = json.load(open(os.path.join(ROOT, '港剧工作区', tag, 'lines.json'), encoding='utf-8'))
for i in range(a, b + 1):
    if i > len(L): break
    x = L[i-1]
    print(f"{i:4d} {x['start']:8.2f}-{x['end']:8.2f} {x['src']:9s} {x.get('yue_ocr','')[:44]}")
