# -*- coding: utf-8 -*-
"""通用行号窥探：python peek_lines.py <tag> <start> <end>"""
import json, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
tag = sys.argv[1]; a = int(sys.argv[2]); b = int(sys.argv[3])
L = json.load(open(os.path.join(ROOT, '港剧工作区', tag, 'lines.json'), encoding='utf-8'))
for i in range(a, b + 1):
    if i > len(L): break
    x = L[i-1]
    print(f"{i:4d} {x['start']:8.2f}-{x['end']:8.2f} {x['src']:9s} {x.get('yue_ocr','')[:44]}")
