# -*- coding: utf-8 -*-
"""合并 gloss_partN.json 并校验 text 命中定稿 SRT（SOP2 第七节）。

用法: python 脚本/中字链/merge_gloss.py <定稿.srt> <gloss_part1.json> [...] <输出.json>
"""
import json
import os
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
from ass3 import clean_text, load_cues  # noqa: E402


def main():
    srt, *rest = sys.argv[1:]
    out = rest[-1]
    parts = rest[:-1]
    texts = {c["text"] for c in load_cues(srt)}
    merged, seen, miss, dup = [], set(), [], []
    for p in parts:
        for x in json.load(open(p, encoding="utf-8")):
            t = clean_text(x.get("text", ""))
            if t not in texts:
                miss.append((p, t))
                continue
            if t in seen:
                dup.append((p, t))
                continue
            seen.add(t)
            merged.append({"text": t, "gloss": x.get("gloss", [])})
    json.dump(merged, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[merge_gloss] {len(parts)} 份 -> {len(merged)} 条；MISS {len(miss)}；DUP {len(dup)} -> {out}")
    for p, t in miss[:20]:
        print("  MISS", p, repr(t))
    for p, t in dup[:20]:
        print("  DUP", p, repr(t))
    return 1 if miss else 0


if __name__ == "__main__":
    sys.exit(main())
