# -*- coding: utf-8 -*-
"""suspicious_wins.py —— 从 report.txt 提取「<<< 可疑」行，自动生成细听窗口清单。

配合 tv_asr_win.py 做系统性交叉验证：不用人翻 report，脚本直接把 ASR 与
画面中字冲突（重叠率<0.3）的段排成 3 秒裸听窗口。

用法：
  python suspicious_wins.py "<report.txt>"              # 打印窗口参数 + 存清单
  python suspicious_wins.py "<report.txt>" --run <视频> <tag>   # 直接调 tv_asr_win.py
"""
import argparse
import os
import re
import subprocess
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

ROW = re.compile(r"^\s*([\d.]+)-\s*([\d.]+)\s*\[\w+\]\s*(.*?)\s*\|\|\s*(.*)<<< 可疑")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--run", nargs=2, metavar=("视频", "tag"), default=None)
    args = ap.parse_args()

    wins = []
    for ln in open(args.report, encoding="utf-8"):
        m = ROW.match(ln)
        if m:
            a, b = float(m.group(1)), float(m.group(2))
            if b - a >= 1.0:
                wins.append((a, b))
    if not wins:
        print("[OK] report 里没有可疑行")
        return 0
    arglist = " ".join(f"{a:.2f}-{b:.2f}" for a, b in wins)
    print(f"[可疑] {len(wins)} 行 -> 细听窗口：\n{arglist}")
    out = os.path.splitext(args.report)[0] + "_wins.txt"
    open(out, "w", encoding="utf-8").write(arglist)
    print(f"  已存 {out}")
    if args.run:
        video, tag = args.run
        cmd = [sys.executable, os.path.join(ROOT, "脚本", "粤字链", "tv_asr_win.py"), video, tag] + arglist.split()
        print("[运行] tv_asr_win.py ...")
        subprocess.run(cmd, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
