# -*- coding: utf-8 -*-
"""纯拼图：复用 audit/_frames 已生成的单帧，10 行/图拼 scan_*.png。
用于 sweep_frames 抽帧已完成但拼图步骤被中断的恢复，不做任何解码。
用法: python assemble_scans.py <tag>
"""
import json, os, sys
from PIL import Image, ImageDraw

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

WORK = os.path.join(ROOT, "港剧工作区")
tag = sys.argv[1]
d = os.path.join(WORK, tag)
out = os.path.join(d, "audit")
tmp = os.path.join(out, "_frames")
L = {x["i"]: x for x in json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))}
ids = [int(x) for x in open(os.path.join(d, "look_lines.txt"), encoding="utf-8").read().split()]
jobs = []
for i in ids:
    p = os.path.join(tmp, f"{i:04d}.png")
    if os.path.isfile(p):
        jobs.append((i, (L[i]["start"] + L[i]["end"]) / 2, p))
missing = [i for i in ids if not os.path.isfile(os.path.join(tmp, f"{i:04d}.png"))]
print(f"[assemble] {len(jobs)} 帧可用 / 缺 {len(missing)} 帧 {missing[:10]}", flush=True)
cw, ch, per = 1600, 160, 10
n = 0
for g in range(0, len(jobs), per):
    chunk = jobs[g:g + per]
    img = Image.new("RGB", (cw, len(chunk) * ch), "white")
    dr = ImageDraw.Draw(img)
    for k, (i, t, p) in enumerate(chunk):
        yy = k * ch
        fp = Image.open(p) if os.path.isfile(p) else Image.new("RGB", (cw, ch - 32), "black")
        img.paste(fp, (0, yy + 20))
        dr.rectangle((0, yy, cw, yy + 20), fill="black")
        o = L[i].get("yue_ocr", ""); f = L[i].get("yue", "")
        dr.text((4, yy + 3), f"#{i} t={t:.1f} OCR[{o}] FUSE[{f}]", fill="yellow")
    op = os.path.join(out, f"scan_{chunk[0][0]:04d}.png")
    img.save(op); n += 1
print(f"[assemble] {n} 张 scan_*.png -> {out}", flush=True)
