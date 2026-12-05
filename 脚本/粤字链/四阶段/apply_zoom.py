# -*- coding: utf-8 -*-
"""通用 zoom 结论写回账本：用法 python apply_zoom.py <tag>
读 zoom_notes.md 的 #行号|最终画面繁体原文|说明，覆盖 画面真值.md 对应行；
应用行去掉尾部半角 ?；未入选行保留原样（其 ? 由判稿阶段统一删除）。
"""
import os, re, sys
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

tag = sys.argv[1]
D = os.path.join(ROOT, "港剧工作区", tag)
z = {}
p = os.path.join(D, "zoom_notes.md")
if not os.path.isfile(p):
    sys.exit("缺 " + p)
for ln in open(p, encoding="utf-8"):
    m = re.match(r"#(\d+)\|([^|]*)\|", ln.strip())
    if m and m.group(2).strip() and m.group(2).strip() != "?":
        z[int(m.group(1))] = m.group(2).strip()
out, changed = [], []
for ln in open(os.path.join(D, "画面真值.md"), encoding="utf-8"):
    m = re.match(r"#(\d+)\|(.*)", ln.strip())
    if m:
        i = int(m.group(1))
        val = z.get(i, m.group(2).strip())
        val = val.rstrip("?").strip() if i in z else val
        if val != m.group(2).strip(): changed.append(i)
        out.append(f"#{i}|{val}\n")
    else:
        out.append(ln)
open(os.path.join(D, "画面真值.md"), "w", encoding="utf-8").writelines(out)
print(f"账本应用 zoom 结论 {len(changed)} 行：{changed}")
print(f"读 zoom_notes {len(z)} 行")
