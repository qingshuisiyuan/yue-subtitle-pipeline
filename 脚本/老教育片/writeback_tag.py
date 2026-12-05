# -*- coding: utf-8 -*-
"""带前缀 tag 的定稿写回：港剧工作区/final/<tag>.txt -> 进行中/<片库>/NN_*.srt

用法：python writeback_tag.py 初01 初02 ... 初12
tag 规则：首字符是片库前缀（史/初/高），后两位是集号。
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
PENDING = os.path.join(ROOT, "港剧工作区", "待校对")
JINXING = os.environ.get("YUE_EDU_JINXING", os.path.join(ROOT, "港剧工作区", "教育片", "进行中"))
MIN_DUR = 0.7

# 前缀 -> 进行中片库目录的关键字
LIB_KEY = {"史": "學歷史", "初": "初小", "高": "高小"}


def ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def find_lib(prefix):
    key = LIB_KEY.get(prefix)
    if not key:
        raise SystemExit(f"未知前缀 {prefix}")
    if not os.path.isdir(JINXING):
        raise SystemExit(f"教育片数据目录不存在：{JINXING}（可用 YUE_EDU_JINXING 指定）")
    hits = [d for d in os.listdir(JINXING)
            if key in d and os.path.isdir(os.path.join(JINXING, d))]
    if len(hits) != 1:
        raise SystemExit(f"前缀 {prefix} 匹配到 {len(hits)} 个片库：{hits}")
    return os.path.join(JINXING, hits[0])


def find_srt(lib, num):
    hits = [f for f in os.listdir(lib)
            if f.startswith(num + "_") and f.lower().endswith(".srt")
            and "_广拼版" not in f and "_粤拼版" not in f]
    if len(hits) != 1:
        raise SystemExit(f"片库 {lib} 集号 {num} 匹配到 {len(hits)} 个 SRT：{hits}")
    return os.path.join(lib, hits[0])


def write_one(tag):
    m = re.match(r"^([史初高])(\d{2})$", tag)
    if not m:
        raise SystemExit(f"tag 格式不对：{tag}")
    prefix, num = m.group(1), m.group(2)
    src = os.path.join(FINAL, f"{tag}.txt")
    if not os.path.exists(src):
        print(f"[跳过] 无定稿文件 {src}")
        return False

    rows = []
    for ln in open(src, encoding="utf-8"):
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        mm = re.match(r"^(\d+(?:\.\d+)?)\s+(\d+(?:\.\d+)?)\s+(.+)$", ln)
        if not mm:
            raise SystemExit(f"[{tag}] 行格式不对：{ln}")
        a, b = float(mm.group(1)), float(mm.group(2))
        if b <= a:
            b = a + MIN_DUR
        rows.append([a, b, mm.group(3).strip()])

    for i in range(1, len(rows)):
        if rows[i][0] < rows[i - 1][1]:
            rows[i - 1][1] = rows[i][0] - 0.03
            if rows[i - 1][1] - rows[i - 1][0] < MIN_DUR:
                rows[i - 1][1] = rows[i - 1][0] + MIN_DUR

    lib = find_lib(prefix)
    srt = find_srt(lib, num)
    with open(srt, "w", encoding="utf-8") as f:
        for i, (a, b, txt) in enumerate(rows, 1):
            f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{txt}\n\n")
    print(f"[{tag}] {len(rows)} 条 -> {os.path.basename(srt)}")

    # 撤销待校对卡片
    card = os.path.join(PENDING, f"{tag}.md")
    if os.path.exists(card):
        os.remove(card)
        items = sorted(x for x in os.listdir(PENDING)
                       if x.endswith(".md") and x != "index.md")
        with open(os.path.join(PENDING, "index.md"), "w", encoding="utf-8") as f:
            f.write("# 待校对队列\n\n" if items else "# 待校对队列\n\n（空）\n")
            for it in items:
                f.write(f"- [{it[:-3]}]({it})\n")
        print(f"   已撤销待校对卡片：{tag}")
    return True


def main():
    tags = sys.argv[1:]
    if not tags:
        raise SystemExit("用法：python writeback_tag.py 初01 初02 ...")
    n = 0
    for tag in tags:
        if write_one(tag):
            n += 1
    print(f"完成：写回 {n} 集")


if __name__ == "__main__":
    main()
