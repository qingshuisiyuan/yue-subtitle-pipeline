# -*- coding: utf-8 -*-
"""人工定稿行（起 止 文本） -> SRT。

用法：python txt2srt.py 01 02 ...    # 读 港剧工作区/final/NN.txt，写回各集目录
行格式：21.35 29.35 各位同学，今日学嘅部首系木字，
"""
import os
import re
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

FINAL = os.path.join(ROOT, "港剧工作区", "final")
EDU_JINXING = os.environ.get("YUE_EDU_JINXING", os.path.join(ROOT, "港剧工作区", "教育片", "进行中"))
MIN_DUR = 0.7


def ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ep_dir(ep):
    if os.path.isdir(EDU_JINXING):
        for d in sorted(os.listdir(EDU_JINXING)):
            if d.startswith(ep + "_") and os.path.isdir(os.path.join(EDU_JINXING, d)):
                return os.path.join(EDU_JINXING, d)
    raise SystemExit(f"找不到第 {ep} 集目录（扫描: {EDU_JINXING}）")


def main():
    for ep in (sys.argv[1:] or [f"{i:02d}" for i in range(1, 11)]):
        p = os.path.join(FINAL, f"{ep}.txt")
        if not os.path.exists(p):
            print(f"[跳过] {ep}")
            continue
        rows = []
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            m = re.match(r"^(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(.+)$", ln)
            if not m:
                raise SystemExit(f"[{ep}] 行格式不对：{ln}")
            a, b, txt = float(m.group(1)), float(m.group(2)), m.group(3).strip()
            if b <= a:
                b = a + MIN_DUR
            rows.append([a, b, txt])

        # 修掉重叠
        for i in range(1, len(rows)):
            if rows[i][0] < rows[i - 1][1]:
                rows[i - 1][1] = rows[i][0] - 0.03
                if rows[i - 1][1] - rows[i - 1][0] < MIN_DUR:
                    rows[i - 1][1] = rows[i - 1][0] + MIN_DUR
        d = ep_dir(ep)
        srt = os.path.join(d, os.path.basename(d) + ".srt")
        with open(srt, "w", encoding="utf-8") as f:
            for i, (a, b, txt) in enumerate(rows, 1):
                f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{txt}\n\n")
        print(f"[{ep}] {len(rows)} 条 -> {srt}")
        # 定稿出了，就把「待校对」卡片撤掉
        pending = os.path.join(ROOT, "港剧工作区", "待校对")
        card = os.path.join(pending, f"{ep}.md")
        if os.path.exists(card):
            os.remove(card)
            items = sorted(x for x in os.listdir(pending) if x.endswith(".md") and x != "index.md")
            with open(os.path.join(pending, "index.md"), "w", encoding="utf-8") as f:
                f.write("# 待校对队列\n\n" if items else "# 待校对队列\n\n（空）\n")
                for it in items:
                    f.write(f"- [{it[:-3]}]({it})\n")
            print(f"   已撤销待校对卡片：{ep}")
        # 顺带提醒过长行
        for a, b, txt in rows:
            if len(txt) > 20:
                print(f"   ! 长行 {a:.2f}({len(txt)}字) {txt}")


if __name__ == "__main__":
    main()
