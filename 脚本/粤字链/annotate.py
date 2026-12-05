# -*- coding: utf-8 -*-
"""注释补齐与统一：密度约每 3~4 句一处；对齐优先，对不上普通话的虚词用色卡。

- 已有 key/gloss 的行不动；缺注释且 i%4==0 的行用词库补一处。
- 重复出现的同一句，注释统一成第一次的写法。
- key.at 不在 zh 的降级成色卡；清掉 null 字段。

用法: python annotate.py 悠01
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

WORK = os.path.join(ROOT, "港剧工作区")

# (粤语片段, 普通话对齐片段, 普通话释义, 是否虚词)
LEX = [
    ("而家", "现在", "现在", True), ("點解", "为什么", "为什么", True),
    ("点解", "为什么", "为什么", True), ("系咪", "是不是", "是不是", True),
    ("唔该", "谢谢", "麻烦你", True), ("咁样", "这样", "这样", True),
    ("嗰个", "那个", "那个", False), ("嗰個", "那个", "那个", False),
    ("呢个", "这个", "这个", False), ("呢個", "这个", "这个", False),
    ("睇", "看", "看", False), ("搵", "找", "找", False),
    ("嚟", "来", "来", True), ("喺", "在", "在", True),
    ("咗", "了", "了", True), ("嘅", "的", "的", True),
    ("佢", "他", "他", True), ("唔", "不", "不", True),
    ("冇", "没", "没", True), ("啲", "些", "些", True),
    ("咁", "这么", "这么", True), ("㗎", "的", "语气词", True),
    ("喎", "哦", "语气词", True), ("啫", "而已", "语气词", True),
]


def clean_keys(x):
    ks = x.get("key")
    if not ks:
        x.pop("key", None)
        return []
    ks = ks if isinstance(ks, list) else [ks]
    good = [k for k in ks if isinstance(k, dict) and k.get("yue") and k.get("at")]
    if good:
        x["key"] = good[0] if len(good) == 1 else good
    else:
        x.pop("key", None)
    return good


def main():
    tag = sys.argv[1]
    d = os.path.join(WORK, tag)
    p = os.path.join(d, "final.json")
    data = json.load(open(p, encoding="utf-8"))

    def nnote(x):
        k = x.get("key")
        nk = len(k) if isinstance(k, list) else (1 if k else 0)
        return nk + len(x.get("gloss") or [])

    added = 0
    for x in data:
        if nnote(x) or x["i"] % 4:
            continue
        for y, zh_at, zh_gloss, g in LEX:
            if y not in x["yue"]:
                continue
            if zh_at in x["zh"]:
                x["key"] = {"yue": y, "at": zh_at}
            else:
                x["gloss"] = [{"yue": y, "zh": zh_gloss, "g": g}]
            added += 1
            break

    # 重复句注释统一（以第一次出现为准）
    seen, unified = {}, 0
    for x in data:
        sig = (x["yue"], x["zh"])
        note = json.dumps({"key": x.get("key"), "gloss": x.get("gloss")},
                          ensure_ascii=False, sort_keys=True)
        if sig in seen:
            if seen[sig] != note:
                first = seen[sig]
                x.pop("key", None)
                x.pop("gloss", None)
                obj = json.loads(first)
                if obj.get("key"):
                    x["key"] = obj["key"]
                if obj.get("gloss"):
                    x["gloss"] = obj["gloss"]
                unified += 1
        else:
            seen[sig] = note

    demoted = 0
    for x in data:
        ks = clean_keys(x)
        valid = []
        for k in ks:
            if k["at"] in x["zh"]:
                valid.append(k)
            else:
                g = {"yue": k["yue"], "zh": "见普通话", "g": False}
                x.setdefault("gloss", []).append(g)
                demoted += 1
        if valid:
            x["key"] = valid[0] if len(valid) == 1 else valid
        elif "key" in x:
            x.pop("key")
        x["gloss"] = [g for g in (x.get("gloss") or []) if g.get("yue")][:3]
        if not x["gloss"]:
            x.pop("gloss", None)
        for k in list(x):
            if x[k] is None:
                x.pop(k)

    json.dump(data, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[注释] 补 {added} / 统一 {unified} / 降级 {demoted}；"
          f"有注释 {sum(1 for x in data if nnote(x))}/{len(data)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
