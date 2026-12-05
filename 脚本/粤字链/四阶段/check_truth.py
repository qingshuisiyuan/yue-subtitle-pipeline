# -*- coding: utf-8 -*-
"""三向比对闸门（文本化交付关，替代「交付前重读拼图」）。

输入 画面真值.md（抄字账本，格式：每行 `#行号|画面原文照抄（繁体照抄）`，置空行写 `#行号|`）。
三个比对方向：
  A 抄字 vs 骨架(怪癖修补后) —— 逐位差异 = zoom 候选；同时打印怪癖映射提示（不自动改写）
  B 抄字 vs 独立旁证(FUSE / asr_win) —— pmis>0 = 疑点（抄字或旁证有一方错，看 zoom 定夺）
  C (--fix) fix*.py 的 yue 必须 = 抄字（norm 后）：同音异字=警告(拼音无损)，
    读音不同=错音(必须改)，字数不等=漏字/多字(必须改) —— 这是「画面关」的最终闸门

用法: python check_truth.py 悠0N [--fix]
输出: 港剧工作区/<tag>/疑点清单.md + 控制台摘要
"""
import argparse
import importlib.util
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tv_fuse import simp          # noqa: E402
from tv_ass import py_tokens      # noqa: E402
from triage import pmis, norm, PUNCT   # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")

# 画面繁体字 → 简体规范写法，opencc t2s 未覆盖、但简体正文会这样写的字。
# 这类差异属于「同一词的字形规范差异」，不是错音：闸门比对前先归一，避免误报。
# 注意：只放「繁→简规范」对，绝不放 有/冇、係/系 这种语义或读音不同的字。
_STD_SIMPLIFY = str.maketrans({
    "祇": "只",   # 祇不過 → 只不过
    "辨": "办",   # 辨法 → 办法（此语境为「办法」的异写）
    "藉": "借",   # 藉住 → 借着（简体正文用「借」）
})


def bases(s):
    return [re.sub(r"\d+$", "", t) for t in py_tokens(simp(norm(s)).translate(_STD_SIMPLIFY), "jyutping")]


def load_truth(tag):
    """解析 画面真值.md → {i: 繁体原文}。"""
    p = os.path.join(WORK, tag, "画面真值.md")
    if not os.path.isfile(p):
        sys.exit(f"缺 {p} —— 先跑 triage.py + sweep_frames.py 抄字")
    out = {}
    for ln in open(p, encoding="utf-8"):
        m = re.match(r"#(\d+)\|(.*)", ln.strip())
        if m:
            out[int(m.group(1))] = m.group(2).strip()
    return out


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--fix", action="store_true", help="同时校验 fix*.py 与画面真值一致")
    ap.add_argument("--zoom-budget", type=int, default=30,
                    help="zoom 预算行数上限（按严重度取前 N，其余行禁 zoom）")
    args = ap.parse_args()

    d = os.path.join(WORK, args.tag)
    L = {x["i"]: x for x in json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))}
    wp = os.path.join(d, "asr_win.json")
    wins = json.load(open(wp, encoding="utf-8")) if os.path.isfile(wp) else []
    qpath = os.path.join(WORK, "quirks_global.json")
    quirks = json.load(open(qpath, encoding="utf-8")).get("merged", {}) if os.path.isfile(qpath) else {}

    truth = load_truth(args.tag)
    fixes = load_fix(args.tag) if args.fix else {}

    sus_a, sus_b, gate = [], [], []
    for i, tr in sorted(truth.items()):
        ln = L.get(i)
        if not ln:
            continue
        ocr = ln.get("yue_ocr", "") or ""
        skel = "".join(quirks.get(c, c) for c in ocr)
        nt, ns = norm(tr), norm(skel)
        if not nt:
            continue                      # 置空行
        # A 抄字 vs 骨架
        if nt != ns:
            if bases(tr) == bases(skel):
                sus_a.append((i, "同音异字", skel, tr))
            else:
                sus_a.append((i, "字面矛盾", skel, tr))
        # B 抄字 vs 旁证
        sec = ln.get("yue", "") if ln.get("src") == "ocr+asr" else None
        if sec is None:
            m = (ln["start"] + ln["end"]) / 2
            best, bo = None, 0
            for w in wins:
                ov = min(ln["end"], w["end"]) - max(ln["start"], w["start"])
                if ov > bo:
                    bo, best = ov, w
            if best and bo > 0:
                sec = simp(best["text"])
        if sec and pmis(tr, sec) > 0 and nt != norm(sec):
            sus_b.append((i, pmis(tr, sec), tr, sec))
        # C fix 校验（交付闸门）
        if args.fix and i in fixes:
            fy = fixes[i]
            if not norm(fy):
                continue
            nf = norm(fy)
            if nf == nt:
                continue
            if bases(fy) == bases(tr):
                gate.append((i, "同音异字(拼音无损)", tr, fy))
            elif len(nf) != len(nt):
                gate.append((i, f"字数不等 画面{len(nt)} 定稿{len(nf)}", tr, fy))
            else:
                gate.append((i, "错音(必须改)", tr, fy))

    # zoom 预算清单：A 类按严重度取前 N（字数/字面矛盾 > 同音异字），B 类仅排序参考
    sev = {"字数不等": 0, "字面矛盾": 1, "同音异字": 2}
    zoom_pool = [x for x in sus_a if "不等" in x[1] or x[1] in sev]
    zoom_pool.sort(key=lambda x: sev.get(x[1].replace("(拼音无损)", ""), 3))
    zoom_list = zoom_pool[: args.zoom_budget]

    rp = os.path.join(d, "疑点清单.md")
    with open(rp, "w", encoding="utf-8") as f:
        f.write(f"# {args.tag} 三向比对疑点清单\n\n")
        f.write(f"抄字行 {len(truth)}；A 骨架矛盾 {len(sus_a)}；B 旁证矛盾 {len(sus_b)}")
        if args.fix:
            f.write(f"；fix 闸门 {len(gate)}")
        f.write("\n\n")
        f.write(f"## 🎯 zoom 预算清单（≤{args.zoom_budget} 行，只有这些行准 zoom；"
                "清单外的行一律拿抄字字面定稿，禁 zoom）\n\n")
        f.write("| # | 类 | 骨架 | 抄字 |\n|---|---|---|---|\n")
        for i, k, s, t in zoom_list:
            f.write(f"| {i} | {k} | {s} | {t} |\n")
        f.write(f"\n## A 骨架矛盾全量（{len(sus_a)} 行，仅文本参考，不 zoom）\n\n")
        f.write("| # | 类 | 骨架 | 抄字 |\n|---|---|---|---|\n")
        for i, k, s, t in sus_a:
            f.write(f"| {i} | {k} | {s} | {t} |\n")
        f.write(f"\n## B 旁证矛盾（{len(sus_b)} 行，ASR 噪声多，仅排序参考，不 zoom）\n\n")
        f.write("| # | 错位数 | 抄字 | 旁证 |\n|---|---|---|---|\n")
        for i, p, t, s in sus_b:
            f.write(f"| {i} | {p} | {t} | {s} |\n")
        if args.fix:
            f.write("\n## C fix 闸门（交付出厂前必须清零「错音/字数不等」）\n\n")
            f.write("| # | 类 | 画面真值 | fix.yue |\n|---|---|---|---|\n")
            for i, k, t, fy in gate:
                f.write(f"| {i} | {k} | {t} | {fy} |\n")

    print(f"[{args.tag}] 抄字 {len(truth)} 行 | A 骨架矛盾 {len(sus_a)} | B 旁证矛盾 {len(sus_b)}"
          + (f" | fix 闸门 {len(gate)}（错音/字数 {sum(1 for g in gate if '同音' not in g[1])} 条必须改）" if args.fix else ""))
    print(f"  zoom 预算 {len(zoom_list)} 行（≤{args.zoom_budget}）| -> {rp}")


if __name__ == "__main__":
    main()
