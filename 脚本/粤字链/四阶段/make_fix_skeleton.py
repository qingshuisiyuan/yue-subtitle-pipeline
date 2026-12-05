# -*- coding: utf-8 -*-
"""从画面真值账本生成 fix 骨架：{i: (简体yue, '__待译__')}，供翻译 agent 填 zh。
用法: python make_fix_skeleton.py 悠06 <起> <止> <输出文件> [注释]
"""
import json, os, re, sys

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
from opencc import OpenCC

WORK = os.path.join(ROOT, "港剧工作区")
cc = OpenCC("t2s")
tag, a, b, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
title = sys.argv[5] if len(sys.argv) > 5 else ""

truth = {}
for ln in open(os.path.join(WORK, tag, "画面真值.md"), encoding="utf-8"):
    m = re.match(r"#(\d+)\|(.*)", ln.strip())
    if m:
        truth[int(m.group(1))] = m.group(2).strip()

lines = [f"# -*- coding: utf-8 -*-", f"# {title or tag+' 定稿 '+str(a)+'-'+str(b)}", "MAP = {"]
for i in range(a, b + 1):
    y = truth.get(i, "")
    ys = cc.convert(y or "")
    # 项目用字修正：OpenCC 会把 嗰→𠮶、喎→㖞，按项目约定改回 嗰/喎；係→系 保持
    ys = ys.replace("\U00020BB6", "嗰").replace("㖞", "喎").replace("揾", "搵")
    if not y:
        lines.append(f"    {i}: (\"\", \"\"),  # 画面无字幕/置空")
    else:
        lines.append(f'    {i}: ("{ys}", "__待译__"),')
lines.append("}")
open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(f"{b-a+1} 行 -> {out}")
