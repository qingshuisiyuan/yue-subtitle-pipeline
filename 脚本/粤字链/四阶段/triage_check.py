# -*- coding: utf-8 -*-
"""用「已看画面的定稿真值(fix*.py)」实测分诊口径，找质量无损的直通判据。

独立旁证（second reading，与 OCR 完全独立的证据）:
  - src=ocr+asr 行: FUSE 列（融合文本）
  - src=ocr 行: asr_win.json 里时间重叠最大的裸听窗文本（繁转简）
  - 都没有: 无法机器验证 → 只能人眼看
门: pmis = 骨架 vs 旁证 位置对齐(jyutping去声调, difflib) 不同位置数。
对比真值分三类: MATCH / CHAR_DIFF(同音字) / PRON_DIFF(拼音会错,真事故)。
名单段(真值置空)不计错。
"""
import difflib
import importlib.util
import json
import os
import re
import sys
from collections import Counter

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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tv_fuse import simp          # noqa: E402
from tv_ass import py_tokens      # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")
PUNCT = "，。！？、,.!?…；：\"「」『』()（） \n"


def norm(s):
    s = simp(s or "").replace("係", "系")
    return "".join(c for c in s if c not in PUNCT)


def bases(s):
    return [re.sub(r"\d+$", "", t) for t in py_tokens(simp(norm(s)), "jyutping")]


def pmis(s, t):
    """位置对齐读音不同位数（骨架 vs 旁证）。"""
    a, b = bases(s), bases(t)
    if not a or not b:
        return 0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    bad = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            bad += max(i2 - i1, j2 - j1)
    return bad


def load_fix(tag):
    d = os.path.join(WORK, tag)
    out = {}
    for fn in sorted(f for f in os.listdir(d) if re.match(r"fix\w*\.py$", f)):
        spec = importlib.util.spec_from_file_location(fn[:-3], os.path.join(d, fn))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        for k, v in getattr(m, "MAP", {}).items():
            out[k] = v[0]
    return out


def load_draft(tag):
    txt = open(os.path.join(WORK, tag, "ocr_draft.md"), encoding="utf-8").read()
    out = {}
    for ln in txt.splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|\s*[\d.]+\s*\|\s*([^|]+)\|", ln)
        if m:
            out[int(m.group(1))] = m.group(2).strip()
    return out


def load_quirks():
    p = os.path.join(WORK, "quirks_global.json")
    if os.path.isfile(p):
        return json.load(open(p, encoding="utf-8")).get("merged", {})
    return {}


def main():
    tag = sys.argv[1]
    d = os.path.join(WORK, tag)
    L = json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))
    cues = json.load(open(os.path.join(d, "cues.json"), encoding="utf-8"))
    wins = []
    wp = os.path.join(d, "asr_win.json")
    if os.path.isfile(wp):
        wins = json.load(open(wp, encoding="utf-8"))
    truth = load_fix(tag)
    draft = load_draft(tag)
    quirks = load_quirks()

    rows = []
    for ln in L:
        i = ln["i"]
        if i not in truth or i not in draft:
            continue
        ocr = ln.get("yue_ocr", "") or ""
        fuse = ln.get("yue", "") or ""
        score = ln.get("score") or 0
        flags = set(ln.get("flags") or [])
        src = ln.get("src", "")
        agree = bool(cues[ln["cue"]].get("agree")) if ln.get("cue") is not None and ln["cue"] < len(cues) else False
        dl = abs(len(norm(ocr)) - len(norm(fuse)))
        # 修复后的骨架（怪癖映射）
        skel = "".join(quirks.get(c, c) for c in draft[i])
        # 独立旁证
        second, second_src = None, None
        if src == "ocr+asr":
            second, second_src = fuse, "fuse"
        else:
            m = (ln["start"] + ln["end"]) / 2
            best, bo = None, 0
            for w in wins:
                ov = min(ln["end"], w["end"]) - max(ln["start"], w["start"])
                if ov > bo:
                    bo, best = ov, w
            if best and bo > 0:
                second, second_src = simp(best["text"]), "asr_win"
        pm = pmis(skel, second) if second else None
        t = norm(truth[i])
        if not t:
            cls = "blank"
        elif t == norm(skel):
            cls = "MATCH"            # 与怪癖修补后的骨架一致
        elif bases(skel) == bases(t):
            cls = "CHAR_DIFF"        # 字不同但读音全同 → 拼音无损
        else:
            cls = "PRON_DIFF"        # 拼音会错（真事故）
        rows.append(dict(i=i, score=score, agree=agree, dl=dl, src=src, flags=flags,
                         pm=pm, second=second_src, cls=cls, skel=skel, draft=draft[i], truth=truth[i]))

    # C3: 证据直通
    for name, min_sc, need_agree in [("C3", 0.85, True), ("C3s", 0.90, True)]:
        buckets = Counter()
        bad = []
        for r in rows:
            if r["cls"] == "blank":
                buckets["blank"] += 1
                continue
            hard = (r["dl"] > 2 or r["score"] < 0.75 or (r["pm"] is not None and r["pm"] > 0))
            direct = (not hard and r["score"] >= min_sc
                      and (r["agree"] or not need_agree)
                      and r["second"] is not None)
            b = "look" if hard else ("direct" if direct else "spot")
            buckets[b] += 1
            if b == "direct" and r["cls"] == "PRON_DIFF":
                bad.append(r)
        dtot = buckets["direct"]
        print(f"[{tag} {name} min_score={min_sc}] look={buckets['look']} spot={buckets['spot']} "
              f"direct={dtot} blank={buckets['blank']} | "
              f"direct 错音 {len(bad)} ({len(bad)/max(1,dtot):.1%})")
        for r in bad[:10]:
            print(f"   ✗ #{r['i']} score={r['score']:.2f} agree={r['agree']} src={r['second']} "
                  f"骨架[{r['skel'][:16]}] 真值[{r['truth'][:16]}]")

    # 对照：C0 现行口径（无 pmis、无旁证）
    buckets = Counter(); bad = []
    for r in rows:
        if r["cls"] == "blank":
            buckets["blank"] += 1; continue
        hard = r["dl"] > 2 or r["score"] < 0.75
        b = "look" if hard else ("direct" if r["score"] >= 0.85 else "spot")
        buckets[b] += 1
        if b == "direct" and r["cls"] == "PRON_DIFF":
            bad.append(r)
    print(f"[{tag} C0现行对照] look={buckets['look']} spot={buckets['spot']} direct={buckets['direct']} "
          f"| direct 错音 {len(bad)} ({len(bad)/max(1,buckets['direct']):.1%})")
    # C3 直通行里「零证据」占比（它们被迫回 look）
    noev = sum(1 for r in rows if r["second"] is None and r["cls"] != "blank")
    print(f"无独立旁证行: {noev}（只能人眼/抽检兜底）")


if __name__ == "__main__":
    main()
