# -*- coding: utf-8 -*-
"""把 OCR 时间轴和 ASR 用字合成一条：时间是硬字幕的，字是对白的。

规则：
  1) 每条硬字幕 = 一条时间轴，起止完全按 OCR（观众看到的时间）；
  2) 一个 ASR 段跨了多条硬字幕时，按重叠时长比例把字切开，优先切在标点上；
  3) 多条 ASR 段落在同一条硬字幕里，按时间顺序拼起来；
  4) ASR 段太长（配乐/歌曲/整段独白）不参与，退回 OCR 的字；
  5) 同一条字幕被切成两段（背景白影误触发）时，首尾相接且文本相似就合回去。

用法：python tv_fuse.py 悠02
输出：港剧工作区/<tag>/lines.json + 待校对.md
"""
import argparse
import json
import os
import re
import sys
from difflib import SequenceMatcher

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
MAX_SEG = 12.0
PUNCT = "。，、！？…—～·「」『』（）()《》〈〉.．,?!"
SPLIT_PUNCT = "。，、！？,?!"


def strip_punct(s):
    s = re.sub(r"\s+", "", s)
    return s.strip(PUNCT)


_CC = None

# opencc t2s 会把这几个粤语专用字转成非规范/禁用字，必须转回来。
# 否则 apply_fix 定稿后 final_lint 报禁用字 ERROR（每集都要事后 patch）。
# 映射来源：喎→㖞、搵→揾、撳→揿/㩒，均为 t2s 的过度简化。
_CANTONESE_KEEP = str.maketrans({
    "㖞": "喎",   # t2s 把 喎 转成 㖞
    "揾": "搵",   # t2s 把 搵 转成 揾
    "揿": "撳",   # t2s 把 撳 转成 揿
    "㩒": "撳",   # 异体写法也归一到规范字
})


def simp(s):
    """统一成简体：OCR 出繁体、ASR 有时出简体，不归一就全判成不同句。
    粤语专用字转换后会被 t2s 转坏，用 _CANTONESE_KEEP 还原。"""
    global _CC
    if _CC is None:
        from opencc import OpenCC
        _CC = OpenCC("t2s")
    return _CC.convert(s).replace("\U00020BB6", "嗰").translate(_CANTONESE_KEEP)


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


# 粤语专用字：OCR 的中文词表读不出它们（喺→咽/条、嗰→个/啊、佢→但/伯、咗→咕、
# 咁→泔、㗎→喋、嚟→嗪、冇→右），所以只要 ASR 在这个位置给的是这些字，就采信 ASR。
CANT = set("嘅咗哋喺佢嗰咩嚟啲咁唔冇噉乜嘢睇搵㗎噃喎囉囖嘅嘞咁")
# 香港写法→项目约定写法
NORM = {"係": "系", "\U00020BB6": "嗰", "喺": "喺"}


def compose(ocr, asr):
    """合成定稿用字：以画面 OCR 的字数与字符为骨架，ASR 只补虚词。

    🚨 2026-11-25 修复重大 bug：ASR 输出的是**繁体**（Qwen3-ASR 提示词要求繁体），
    OCR 这边已经 simp() 成简体。旧版直接 SequenceMatcher(ocr简体, asr繁体)，
    两边字形不同 → 大量「replace」→ ASR 把画面上的字整段替换掉/吞掉。
    例：画面「叫样喇请你睇下呢啦嘟先」11字，被 ASR「請你睇下呢啲嘢先」8字吞成
    「请你睇下呢啲嘢先」，丢掉开头的「咁樣喇」，拼音自然跟着缺。

    修复：先把 asr 转简体再比对，SequenceMatcher 才能正确识别「相同字」，
    delete（OCR 有 ASR 无）的分支会保留画面字，字数不再丢。
    """
    if not asr:
        return ocr, 0
    if not ocr:
        return asr, 0
    asr = simp(asr)          # ← 关键：ASR 繁体 → 简体，与 OCR 同一字形空间
    sm = SequenceMatcher(None, ocr, asr)
    out, dropped, fixed = [], 0, 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        o, a = ocr[i1:i2], asr[j1:j2]
        if tag == "equal":
            out.append(a)
        elif tag == "delete":       # OCR 有、ASR 没有 → ASR 漏字，补回
            out.append(o)
            fixed += 1
        elif tag == "insert":       # ASR 多出来的 → 削掉
            dropped += 1
        else:                       # 同一位置两边不一样 → 信 ASR 的粤语字
            out.append(a)
            fixed += 1
    return "".join(out), fixed, dropped


def split_text(text, weights):
    """按 weights 比例把 text 切开，尽量切在标点后面。"""
    if len(weights) == 1:
        return [text]
    total = sum(weights) or 1.0
    cuts, acc = [], 0.0
    for w in weights[:-1]:
        acc += w
        pos = int(round(len(text) * acc / total))
        best = None
        for dd in range(0, 4):
            for p in (pos + dd, pos - dd):
                if 0 < p < len(text) and text[p - 1] in SPLIT_PUNCT:
                    best = p
                    break
            if best is not None:
                break
        cuts.append(best if best is not None else pos)
    out, prev = [], 0
    for c in cuts + [len(text)]:
        out.append(text[prev:c])
        prev = c
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    args = ap.parse_args()

    d = os.path.join(WORK, args.tag)
    cues = json.load(open(os.path.join(d, "cues.json"), encoding="utf-8"))
    asr = json.load(open(os.path.join(d, "asr.json"), encoding="utf-8"))

    pieces = {i: [] for i in range(len(cues))}
    for s in asr:
        text = s["text"].strip()
        if s["dur"] > MAX_SEG or not strip_punct(text):
            continue
        ov = [(i, overlap(cues[i]["start"], cues[i]["end"], s["start"], s["end"]))
              for i in range(len(cues))]
        ov = [(i, o) for i, o in ov if o >= 0.12]
        if not ov:
            continue
        ov.sort(key=lambda x: cues[x[0]]["start"])
        parts = split_text(text, [o for _, o in ov])
        for (i, _o), p in zip(ov, parts):
            if strip_punct(p):
                pieces[i].append((s["start"], strip_punct(p)))

    lines = []
    for i, c in enumerate(cues):
        ocr = strip_punct(simp(c["text"]))
        asr_txt = strip_punct("".join(p for _t, p in sorted(pieces[i])))
        flag, fixed = [], 0
        if not ocr and not asr_txt:
            continue
        if not asr_txt:
            yue, src = ocr, "ocr"
            flag.append("ASR空")
        elif not ocr:
            yue, src = asr_txt, "asr"
            flag.append("OCR空")
        else:
            yue, fixed, dropped = compose(ocr, asr_txt)
            src = "ocr+asr" if fixed else "ocr"
            # 只有「ASR 多字被削掉」才需要人看：那种位置最容易削错
            if dropped:
                flag.append("需复核")
            if abs(len(asr_txt) - len(ocr)) > max(4, len(ocr) * 0.7):
                flag.append("长度差")
        for a, b in NORM.items():
            yue = yue.replace(a, b)
        lines.append({"i": i + 1, "cue": i, "start": c["start"], "end": c["end"],
                      "yue": simp(yue), "yue_ocr": ocr, "src": src,
                      "score": c.get("score", 0), "flags": flag})

    def similar(a, b):
        if min(len(a), len(b)) < 3:
            return False
        return a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.55

    merged = []
    for x in lines:
        if merged:
            prev = merged[-1]
            gap = x["start"] - prev["end"]
            # 长得像的分不清是同一条被切开，还是两句话 —— 一律合，宁合勿断
            if gap <= 0.14 and similar(x["yue"], prev["yue"]):
                prev["end"] = x["end"]
                if len(x["yue"]) > len(prev["yue"]):
                    prev["yue"], prev["src"] = x["yue"], x["src"]
                prev["flags"] = [f for f in set(prev["flags"] + x["flags"]) if f != "ASR空"]
                continue
            # 不到 0.9 秒的碎片（硬字幕最短也有一秒多）并进前一条
            if gap <= 0.02 and x["end"] - x["start"] < 0.9 and len(prev["yue"]) >= 4:
                prev["end"] = x["end"]
                # 碎片是被切开的后半截才拼，否则只延长（避免把两个版本粘一起）
                if x["yue"] not in prev["yue"] and "角" not in prev["yue"][-2:]:
                    prev["yue"] += x["yue"]
                continue
        merged.append(x)
    for n, x in enumerate(merged, 1):
        x["i"] = n
    lines = merged

    json.dump(lines, open(os.path.join(d, "lines.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    bad = [x for x in lines if [f for f in x["flags"] if f != "OCR补字"]]
    with open(os.path.join(d, "待校对.md"), "w", encoding="utf-8") as f:
        f.write(f"# {args.tag} 待校对\n\n")
        f.write(f"共 {len(lines)} 条，需注意 {len(bad)} 条。\n\n")
        f.write("| # | 起 | 止 | 时长 | 定稿用字 | OCR 原字 | 标记 |\n")
        f.write("|---|---|---|---|---|---|---|\n")
        for x in lines:
            f.write(f"| {x['i']} | {x['start']:.2f} | {x['end']:.2f} | "
                    f"{x['end'] - x['start']:.2f} | {x['yue']} | {x['yue_ocr']} | "
                    f"{'/'.join(x['flags'])} |\n")

    print(f"[完成] {len(lines)} 条，ASR 供字 {sum(1 for x in lines if x['src'] == 'asr')} 条，"
          f"需注意 {len(bad)} 条 -> {d}\\lines.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
