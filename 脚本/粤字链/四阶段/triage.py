# -*- coding: utf-8 -*-
"""抄字分诊（2026-11-25 v2，EP05 实测校准后的最终口径）。

实测结论（用 753 行已看画面真值验证）：
  - 「高分直通行不看图」最严判据下仍有 ~3-7% 错音（OCR 与 ASR 一起错的行
    只有看画面能救，例：#154 骨架「主37-82」asr_win 也读「主」，画面其实是
    「37-82」）→ **画面抄字必须覆盖全部内容行，这是质量不变量**。
  - 机器可做的：给每行配「独立旁证」（FUSE/asr_win 裸听文本）+ 位置对齐读音
    比对(pmis) + 怪癖映射提示，把抄字和判稿的注意力引向真正的高危行。

用法: python triage.py 悠0N [--skip 24-69,748-753]
输出:
  港剧工作区/<tag>/look_lines.txt   全部内容行号（排除 skip 区间），供 sweep_frames 抄字拼图
  港剧工作区/<tag>/triage.json      每行 {prior, pmis, sec, why} —— prior=high 的行抄字/判稿时优先
"""
import argparse
import difflib
import json
import os
import re
import sys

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

sys.path.insert(0, ROOT)
from tv_fuse import simp          # noqa: E402
from tv_ass import py_tokens      # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")
PUNCT = "，。！？、,.!?…；：\"「」『』()（） \n\u3000-－"


def norm(s):
    return "".join(c for c in simp(s or "").replace("係", "系") if c not in PUNCT)


def bases(s):
    return [re.sub(r"\d+$", "", t) for t in py_tokens(simp(norm(s)), "jyutping")]


def pmis(s, t):
    """位置对齐读音不同位数（difflib 对齐，去声调）。"""
    a, b = bases(s), bases(t)
    if not a or not b:
        return 0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal")


def parse_ranges(s):
    out = []
    for part in filter(None, s.split(",")):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return set(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--skip", default="", help="置空段行号，如 24-69,748-753")
    args = ap.parse_args()

    d = os.path.join(WORK, args.tag)
    L = json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))
    cues = json.load(open(os.path.join(d, "cues.json"), encoding="utf-8"))
    wp = os.path.join(d, "asr_win.json")
    wins = json.load(open(wp, encoding="utf-8")) if os.path.isfile(wp) else []
    qpath = os.path.join(WORK, "quirks_global.json")
    quirks = json.load(open(qpath, encoding="utf-8")).get("merged", {}) if os.path.isfile(qpath) else {}

    skip = parse_ranges(args.skip)
    rows, ids = [], []
    for ln in L:
        i = ln["i"]
        if i in skip or not (ln.get("yue_ocr", "") or ln.get("yue", "")):
            continue
        ids.append(i)
        ocr = ln.get("yue_ocr", "") or ""
        fuse = ln.get("yue", "") or ""
        src = ln.get("src", "")
        score = ln.get("score") or 0
        agree = bool(cues[ln["cue"]].get("agree")) if ln.get("cue") is not None and ln["cue"] < len(cues) else False
        dl = abs(len(norm(ocr)) - len(norm(fuse)))
        skel = "".join(quirks.get(c, c) for c in ocr)
        # 独立旁证：ASR 融合列 / asr_win 裸听窗（繁转简）
        sec, sec_src = None, None
        if src == "ocr+asr":
            sec, sec_src = fuse, "fuse"
        else:
            m = (ln["start"] + ln["end"]) / 2
            best, bo = None, 0
            for w in wins:
                ov = min(ln["end"], w["end"]) - max(ln["start"], w["start"])
                if ov > bo:
                    bo, best = ov, w
            if best and bo > 0:
                sec, sec_src = simp(best["text"]), "asr_win"
        pm = pmis(skel, sec) if sec else None
        why = []
        # pmis 单位差多为 ASR 吞虚词噪声（实测 88% 行会中），≥2 处才算真矛盾
        if pm is not None and pm >= 2:
            why.append(f"旁证矛盾{pm}处")
        if dl > 2:
            why.append(f"字数差{dl}")
        if score < 0.75:
            why.append(f"低置信{score:.2f}")
        prior = "high" if (why or (pm is None and score < 0.9)) else "low"
        rows.append(dict(i=i, prior=prior, pmis=pm, sec=sec_src,
                         score=round(score, 2), agree=agree, dl=dl, why=why))

    out = {"lines": rows, "skip": sorted(skip),
           "stats": {"view": len(rows),
                     "high": sum(1 for r in rows if r["prior"] == "high"),
                     "low": sum(1 for r in rows if r["prior"] == "low"),
                     "scans_10per": (len(rows) + 9) // 10}}
    json.dump(out, open(os.path.join(d, "triage.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    with open(os.path.join(d, "look_lines.txt"), "w", encoding="utf-8") as f:
        f.write(" ".join(map(str, ids)))

    s = out["stats"]
    print(f"[{args.tag}] 内容行 {s['view']}（skip {len(skip)}）| 高危优先 {s['high']} | "
          f"自洽 {s['low']} | 抄字拼图 {s['scans_10per']} 张(10行/图)")
    print(f"  look_lines.txt / triage.json -> {d}")
    print("  流程：① sweep_frames 按此清单拼图 → 抄字进 画面真值.md（全行都要抄）")
    print("        ② check_truth.py 三向比对出疑点清单 → 疑点行 zoom")
    print("        ③ 判稿只读 画面真值.md 文本（零图片上下文）写 fix*.py")


if __name__ == "__main__":
    main()
