# -*- coding: utf-8 -*-
"""把 fix*.py 的 {i:(yue,zh[,extra])} 映射应用到 lines.json，生成 final.json。

用法: python apply_fix.py 悠01 [--fill-empty]
fix 文件必须导出 MAP（dict）。extra 可含 key / gloss；第三项省略时由 annotate.py 补。
"""
import argparse
import glob
import importlib.util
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
from tv_fuse import simp  # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--fill-empty", action="store_true", help="未映射的非对白行留空")
    args = ap.parse_args()
    d = os.path.join(WORK, args.tag)
    lines = json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))
    mapping = {}
    for f in sorted(glob.glob(os.path.join(d, "fix*.py"))):
        spec = importlib.util.spec_from_file_location(os.path.basename(f)[:-3], f)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        mp = getattr(m, "MAP", None)
        if not isinstance(mp, dict):
            print(f"[跳过] {f} 没有 MAP", file=sys.stderr)
            continue
        for i, v in mp.items():
            if i in mapping:
                print(f"[警告] #{i} 在多个 fix 文件里重复，后者覆盖", file=sys.stderr)
            mapping[i] = v

    missing = [x["i"] for x in lines if x["i"] not in mapping]
    if missing and not args.fill_empty:
        raise SystemExit(f"还有 {len(missing)} 行未定稿: {missing[:60]}")
    out = []
    for ln in lines:
        v = mapping.get(ln["i"])
        if v is None:
            if ln.get("yue"):
                raise SystemExit(f"#{ln['i']} 有粤语文本但没有译文，拒绝留空")
            v = ("", "")
        yue, zh = v[0], v[1]
        extra = v[2] if len(v) > 2 and isinstance(v[2], dict) else {}
        item = {"i": ln["i"], "yue": simp(yue or ""), "zh": (zh or "").strip()}
        if extra.get("key"):
            item["key"] = extra["key"]
        if extra.get("gloss"):
            item["gloss"] = extra["gloss"]
        out.append(item)
    p = os.path.join(d, "final.json")
    json.dump(out, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[定稿] {len(out)} 条 -> {p}；注释 {sum(1 for x in out if x.get('key') or x.get('gloss'))} 条")
    return 0


if __name__ == "__main__":
    sys.exit(main())
