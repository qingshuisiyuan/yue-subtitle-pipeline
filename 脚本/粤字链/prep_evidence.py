# -*- coding: utf-8 -*-
"""把 OCR / ASR / 固定窗重听的证据按行号并排，供逐条定稿。

用法: python prep_evidence.py 悠01
输出: evidence.txt（分组详版）, compact.txt（一行一条）, translate_list.txt（只列 yue）
"""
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

WORK = os.path.join(ROOT, "港剧工作区")


_CC = None


def simp(s):
    global _CC
    if _CC is None:
        from opencc import OpenCC
        _CC = OpenCC("t2s")
    return _CC.convert(s or "")


def load(d, name):
    p = os.path.join(d, name)
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else []


def near(a, b, segs):
    out = []
    for s in segs:
        if s["end"] < a - 0.25 or s["start"] > b + 0.25:
            continue
        t = (s.get("text") or "").strip()
        if t:
            out.append(f"[{s['start']:.1f}-{s['end']:.1f}]{simp(t)}")
    return " / ".join(out) or "—"


def main():
    tag = sys.argv[1]
    d = os.path.join(WORK, tag)
    lines = load(d, "lines.json")
    asr = load(d, "asr.json")
    win = load(d, "asr_win.json")
    if not lines:
        raise SystemExit("缺 lines.json")

    ev, comp, tl = [], [], []
    for ln in lines:
        a, b = ln["start"], ln["end"]
        asrt = near(a, b, asr)
        wint = near(a, b, win)
        flags = "/".join(ln.get("flags") or []) or "-"
        ev.append(f"#{ln['i']:03d} {a:7.2f}-{b:7.2f} [{flags}]\n"
                  f"  FUSE: {ln.get('yue', '')}\n"
                  f"  OCR : {ln.get('yue_ocr', '')}\n"
                  f"  ASR : {asrt}\n"
                  f"  WIN : {wint}\n")
        def cut(x):
            return x if len(x) <= 110 else x[:107] + "..."
        comp.append(f"{ln['i']}|{a:.2f}-{b:.2f}|{cut(ln.get('yue', ''))}|"
                    f"{cut(ln.get('yue_ocr', ''))}|{cut(asrt)}|{cut(wint)}|{flags}")
        tl.append(f"{ln['i']}|{ln.get('yue', '')}")
    open(os.path.join(d, "evidence.txt"), "w", encoding="utf-8").write("\n".join(ev))
    open(os.path.join(d, "compact.txt"), "w", encoding="utf-8").write("\n".join(comp) + "\n")
    open(os.path.join(d, "translate_list.txt"), "w", encoding="utf-8").write("\n".join(tl) + "\n")
    print(f"[证据] {len(lines)} 条 -> {d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
