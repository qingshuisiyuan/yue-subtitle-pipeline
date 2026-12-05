# -*- coding: utf-8 -*-
"""生成 tv_asr_win.py 的重听区间：asr 长段(>12s) + lines ASR空 连续段，加余量、相邻并段。"""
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
tag = sys.argv[1] if len(sys.argv) > 1 else "悠04"
d = os.path.join(WORK, tag)

asr = json.load(open(os.path.join(d, "asr.json"), encoding="utf-8"))
lines = json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))

spans = []
# 1) asr 长段
for a in asr:
    dur = a["end"] - a["start"]
    if dur > 12:
        spans.append((a["start"], a["end"], "asr长段%.1fs" % dur))
# 2) lines 中 ASR空 连续行
run = None
for ln in lines:
    flags = ln.get("flags") or []
    if "ASR空" in flags:
        if run is None:
            run = [ln["start"], ln["end"]]
        else:
            run[1] = max(run[1], ln["end"])
    else:
        if run is not None:
            spans.append((run[0], run[1], "ASR空连行"))
            run = None
if run is not None:
    spans.append((run[0], run[1], "ASR空连行"))

# 加余量 0.8s，相邻 <1.2s 并段
spans.sort()
merged = []
for a, b, tag_ in spans:
    a2, b2 = max(0, a - 0.8), b + 0.8
    if merged and a2 - merged[-1][1] < 1.2:
        merged[-1][1] = max(merged[-1][1], b2)
        merged[-1][2].add(tag_)
    else:
        merged.append([a2, b2, {tag_}])

total = sum(b - a for a, b, _ in merged)
print(f"# {tag} 重听区间 共 {len(merged)} 个 / {total:.0f}s")
for a, b, ts in merged:
    print(f"{a:.1f}-{b:.1f}  ({'+'.join(sorted(ts))})")
