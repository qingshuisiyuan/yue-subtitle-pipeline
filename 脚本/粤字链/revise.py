# -*- coding: utf-8 -*-
"""融合后清洗：非对白段留行位清空内容；粤语虚词错字批量修；固定窗重听补纯 OCR 行。

用法:
  python revise.py 悠01 --blank 2700-2780 [--blank ...] [--win]
修改 lines.json（行数和 i 不变），写 revise.log。
"""
import argparse
import json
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

sys.path.insert(0, ROOT)
from tv_fuse import simp  # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")

# 只修正已确认的 OCR/ASR 错字形式，词边界收紧，避免误伤正常用字
FIX = [
    (r"晤", "唔"), (r"傈", "系"), (r"泔", "咁"), (r"嗪", "嚟"),
    (r"喋(?=咁|嘅|嗰|啦|喎)", "㗎"), (r"(?<=[我你佢])既(?=[\u4e00-\u9fff])", "嘅"),
    (r"(?<=[呢嗰咁點点])既(?=[\u4e00-\u9fff])", "嘅"),
    (r"(?<=[我你佢])地(?=[\u4e00-\u9fff])", "哋"),
    (r"(?<=[我你佢])條(?=[\u4e00-\u9fff])", "喺"),
    (r"黎(?=(?:度|到|嘅|啦|睇|講|讲))", "嚟"),
    (r"個(?=(?:人|日|間|间|時|时|陣|阵|啲|咁|樣|样))", "嗰"),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--blank", action="append", default=[], help="起-止：非对白段，保留行位清空文本")
    ap.add_argument("--win", action="store_true", help="用 asr_win.json 补 ASR空 行")
    args = ap.parse_args()
    d = os.path.join(WORK, args.tag)
    p = os.path.join(d, "lines.json")
    lines = json.load(open(p, encoding="utf-8"))
    log = []

    spans = []
    for s in args.blank:
        a, b = s.split("-")
        spans.append((float(a), float(b)))
    win = []
    if args.win and os.path.isfile(os.path.join(d, "asr_win.json")):
        win = json.load(open(os.path.join(d, "asr_win.json"), encoding="utf-8"))

    for ln in lines:
        mid = (ln["start"] + ln["end"]) / 2
        if any(a <= mid <= b for a, b in spans):
            if ln.get("yue") or ln.get("yue_ocr"):
                log.append(f"#{ln['i']} 非对白段清空 [{ln['start']:.2f}] {ln['yue']}")
            ln["yue"], ln["yue_ocr"] = "", ""
            ln["flags"] = sorted(set((ln.get("flags") or []) + ["非对白"]))
            continue
        old = ln.get("yue", "")
        for pat, rep in FIX:
            old = re.sub(pat, rep, old)
        old = simp(old)
        if old != ln.get("yue", ""):
            log.append(f"#{ln['i']} 修字 {ln['yue']} -> {old}")
            ln["yue"] = old
        if win and ("ASR空" in (ln.get("flags") or []) or len(old) <= 2):
            cands = []
            for w in win:
                ov = min(ln["end"], w["end"]) - max(ln["start"], w["start"])
                if ov > 0.3:
                    cands.append((ov, simp(w.get("text", ""))))
            if not cands:
                continue
            cands.sort(reverse=True)
            txt = re.sub(r"[，。！？、,.!?\s]", "", cands[0][1])
            if txt and 0.6 <= len(txt) / max(1, len(old) or len(txt)) <= 1.4 and txt != old:
                log.append(f"#{ln['i']} 重听补字 {old} -> {txt}")
                ln["yue"] = txt
                ln["flags"] = sorted(set((ln.get("flags") or []) + ["重听补"]))

    json.dump(lines, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(d, "revise.log"), "w", encoding="utf-8").write("\n".join(log) + "\n")
    print(f"[revise] {len(log)} 处修改 -> {d}\\revise.log")
    return 0


if __name__ == "__main__":
    sys.exit(main())
