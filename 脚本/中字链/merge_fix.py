# -*- coding: utf-8 -*-
"""merge_fix.py —— 合并执行中字源片定稿批次的 fix_partN.py（SOP2 第三节）

用法：
  python merge_fix.py "<定稿目标.srt>" 港剧工作区/<tag>/fix_part1.py [港剧工作区/<tag>/fix_part2.py ...]

行为：
  1. 依次加载各 fix 模块，收集 FIXES / GLOBALS；
  2. FIXES 键冲突（同一 cue 在多批定义且值不同）→ 报错退出，批次边界应互斥；
  3. GLOBALS 顺序去重合并；每条先按 FIXES 替换，再过 GLOBALS；
  4. 备份原 SRT 到 工作区根目录 备份/<时间戳>/，重编号写回（UTF-8-BOM，SRT 标准格式）。

格式约定（同模板 港剧工作区/外00/fix_ep01_v1.py）：
  FIXES   = {cue原始序号: "新文本" 或 None(整条删除)}
  GLOBALS = [("𠮶", "嗰"), ...]
"""
import importlib.util
import os
import shutil
import sys
import time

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



def load(path):
    spec = importlib.util.spec_from_file_location(
        os.path.splitext(os.path.basename(path))[0], path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    argv = sys.argv[1:]
    if len(argv) < 2:
        raise SystemExit("用法: python merge_fix.py <srt> <fix_part1.py> [...]")
    srt, fix_files = argv[0], argv[1:]
    FIXES, GLOBALS, seen_g = {}, [], set()
    for p in fix_files:
        m = load(p)
        for k, v in getattr(m, "FIXES", {}).items():
            if k in FIXES and FIXES[k] != v:
                raise SystemExit(f"[冲突] cue {k} 定义不一致：{FIXES[k]!r} vs {v!r}（{p}）")
            FIXES[k] = v
        for pair in getattr(m, "GLOBALS", []):
            if pair not in seen_g:
                seen_g.add(pair)
                GLOBALS.append(pair)

    text = open(srt, encoding="utf-8-sig").read().replace("\r\n", "\n")
    blocks = [b for b in text.strip().split("\n\n") if b.strip()]
    n0 = len(blocks)
    out, n_fix, n_del = [], 0, 0
    for b in blocks:
        lines = b.strip().split("\n")
        idx = int(lines[0])
        if idx in FIXES:
            new = FIXES[idx]
            if new is None:
                n_del += 1
                continue
            lines[2] = new
            n_fix += 1
        txt = lines[2]
        for a, bb in GLOBALS:
            txt = txt.replace(a, bb)
        lines[2] = txt
        out.append(lines)

    root = os.path.dirname(os.path.dirname(os.path.abspath(srt)))
    bak = os.path.join(root, "备份", time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(bak, exist_ok=True)
    shutil.copy2(srt, os.path.join(bak, os.path.basename(srt)))
    with open(srt, "w", encoding="utf-8-sig", newline="\n") as f:
        for i, lines in enumerate(out, 1):
            f.write(f"{i}\n{lines[1]}\n{lines[2]}\n\n")
    print(f"[merge_fix] 原 {n0} 条 -> {len(out)} 条；替换 {n_fix} / 删除 {n_del}；"
          f"GLOBALS {len(GLOBALS)} 组；备份 -> {bak}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
