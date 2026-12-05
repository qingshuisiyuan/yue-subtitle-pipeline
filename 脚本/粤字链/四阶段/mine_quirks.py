# -*- coding: utf-8 -*-
"""从「已看画面的定稿真值(fix*.py)」挖掘 OCR 怪癖映射，供 ocr2yue/triage 复用。

思路：等长行里，骨架字 != 真值字 的替换大多是**系统性 OCR 误认**（喋→㗎、悟→唔、
喉→喺…），看一遍就能学出来，下批行/下一集直接机器修，不用再烧眼睛。
门控防agent笔误污染：替换次数≥3 且占该源字出现次数≥50%，或次数≥8。

用法: python mine_quirks.py 悠05 [悠04 ...]
输出: 港剧工作区/quirks_global.json  {"merged": {src:tgt}, "by_ep": {...}}
"""
import importlib.util
import json
import os
import re
import sys
from collections import Counter, defaultdict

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
from tv_fuse import simp   # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")
PUNCT = "，。！？、,.!?…；：\"「」『』()（） \n"


def norm(s):
    s = simp(s or "").replace("係", "系")
    return "".join(c for c in s if c not in PUNCT)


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


def main():
    pairs = Counter()                       # (src,tgt) -> 次数
    src_total = Counter()                   # src 出现总次数（含替换成功位）
    by_ep = {}
    for tag in sys.argv[1:]:
        truth = load_fix(tag)
        draft = load_draft(tag)
        ep = Counter()
        for i, t in truth.items():
            s = draft.get(i)
            if not s:
                continue
            s, t = norm(s), norm(t)
            if len(s) != len(t):
                continue                     # 不等长行本来就该人眼看，不进挖掘
            for a, b in zip(s, t):
                if a != b:
                    pairs[(a, b)] += 1
                    ep[(a, b)] += 1
                src_total[a] += 1
        by_ep[tag] = {f"{a}>{b}": c for (a, b), c in ep.most_common()}
        print(f"[{tag}] 等长可比行已挖掘，替换对 {len(ep)} 种")

    merged = {}
    for (a, b), c in pairs.items():
        share = c / max(1, src_total[a])
        if (c >= 3 and share >= 0.5) or c >= 8:
            merged[a] = b
    out = {"merged": merged, "by_ep": by_ep}
    p = os.path.join(WORK, "quirks_global.json")
    json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n合并怪癖映射 {len(merged)} 条 -> {p}")
    for (a, b), c in pairs.most_common(30):
        flag = "✓" if a in merged else "×"
        print(f"  {flag} {a}→{b}  ×{c}  (占{c/max(1,src_total[a]):.0%})")


if __name__ == "__main__":
    main()
