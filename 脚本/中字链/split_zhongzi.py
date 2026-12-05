# -*- coding: utf-8 -*-
"""SOP2 批次切片助手：按 cue 序号把草稿 SRT / report / asr_win 切成 N 份。

用法:
  python 脚本/中字链/split_zhongzi.py <草稿.srt> <report.txt> <asr_win.json> [N=4]

输出（都写在 report 同目录）:
  srt_partN.txt      原 cue 号保留的子集（agent 只读本批，FIXES 键仍用原号）
  report_partN.txt   按时间边界切出的 report 行（保留原头部）
  asr_win_partN.json 按时间边界切出的细听窗
  batch_summary.txt  每批 cue 区间 + 时间边界，供派工 prompt 直接引用
"""
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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



def srt_time(s):
    m = re.match(r"(\d+):(\d+):(\d+),(\d+)", s)
    if not m:
        return 0.0
    h, mi, sec, ms = map(int, m.groups())
    return h * 3600 + mi * 60 + sec + ms / 1000


def parse_srt(path):
    text = open(path, encoding="utf-8-sig").read().replace("\r\n", "\n")
    blocks = [b.strip() for b in text.strip().split("\n\n") if b.strip()]
    cues = []
    for b in blocks:
        ln = b.split("\n")
        if len(ln) >= 3:
            a, z = ln[1].split("-->")
            cues.append((int(ln[0]), srt_time(a.strip()), srt_time(z.strip()), "\n".join(ln[2:])))
    return cues, blocks


def main():
    srt, report, winpath = sys.argv[1:4]
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    outdir = os.path.dirname(os.path.abspath(report))
    cues, blocks = parse_srt(srt)
    per = math.ceil(len(cues) / n)
    ranges = [(i + 1, min(i + per, len(cues))) for i in range(0, len(cues), per)]
    bounds = [cues[a - 1][1] for a, _ in ranges] + [cues[-1][2] + 1]
    rep_lines = open(report, encoding="utf-8").read().splitlines()
    head = [ln for ln in rep_lines[:6] if not re.match(r"^\s*[\d.]+\s*-\s*[\d.]+\s*\[", ln)]
    body = [ln for ln in rep_lines if re.match(r"^\s*[\d.]+\s*-\s*[\d.]+\s*\[", ln)]
    wins = json.load(open(winpath, encoding="utf-8"))
    summary = []
    for k, (a, b) in enumerate(ranges, 1):
        lo, hi = bounds[k - 1], bounds[k]
        sel = [blk for blk in blocks if a <= int(blk.split("\n")[0]) <= b]
        open(os.path.join(outdir, f"srt_part{k}.txt"), "w", encoding="utf-8").write("\n\n".join(sel) + "\n\n")
        rp = []
        for ln in body:
            m = re.match(r"^\s*([\d.]+)\s*-\s*([\d.]+)", ln)
            if m and float(m.group(1)) < hi and float(m.group(2)) >= lo:
                rp.append(ln)
        open(os.path.join(outdir, f"report_part{k}.txt"), "w", encoding="utf-8").write(
            "\n".join(head) + "\n" + "\n".join(rp) + "\n")
        wp = [w for w in wins if w["start"] < hi and w["end"] >= lo]
        json.dump(wp, open(os.path.join(outdir, f"asr_win_part{k}.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        summary.append(f"part{k}: cue {a}-{b} ({b-a+1}条), {lo:.2f}-{hi:.2f}s, "
                       f"report {len(rp)}行, win {len(wp)}窗")
    open(os.path.join(outdir, "batch_summary.txt"), "w", encoding="utf-8").write("\n".join(summary) + "\n")
    print(f"[切片] {len(cues)} 条 -> {len(ranges)} 批；{outdir}")
    print("\n".join(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
