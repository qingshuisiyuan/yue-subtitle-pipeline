# -*- coding: utf-8 -*-
"""P2: 片头/片尾名单预检（fuse 后运行）。
启发式：连续 ≥15 行纯 OCR（无 ASR）且中间无对白，通常是标题卡+日文名单。
用法: python detect_skip.py <tag>  -> 打印候选行号区间（仅建议，须抽帧确认）
"""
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

WORK = os.path.join(ROOT, '港剧工作区')
tag = sys.argv[1]
L = json.load(open(os.path.join(WORK, tag, 'lines.json'), encoding='utf-8'))
run = []
out = []
for x in L + [{'i': 10**9, 'src': 'asr'}]:
    if x.get('src') == 'ocr':
        run.append(x)
    else:
        if len(run) >= 15 and run[0]['start'] < 0.25 * L[-1]['end']:
            out.append((run[0]['i'], run[-1]['i'], run[0]['start'], run[-1]['end']))
        run = []
if not out: print('未发现 ≥15 行连续纯 OCR 段（仍需人工抽帧确认片头）')
for a,b,t1,t2 in out:
    print(f'候选置空段: #{a}–#{b}  ({t1:.1f}s–{t2:.1f}s)  ← 抽帧确认后写入 --skip')