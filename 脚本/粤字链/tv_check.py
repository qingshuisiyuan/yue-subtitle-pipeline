# -*- coding: utf-8 -*-
"""交付前自检：自动挑出「机器不可信」的字和行，抽帧拼图供批量核对。

用法：
  python tv_check.py 悠02f                    # 全项检查，出报告 + 拼图
  python tv_check.py 悠02f --asr              # 额外跑固定窗裸听复核（耗时，GPU）

检查项（全部可在 CPU 上做，秒级）：
  1. 形近字：門/閂、係/系、個/嗰、日/曰、土/士 等 —— OCR/ASR 都不可靠，必须看图
  2. 低置信 OCR：cues.json 里 score<0.80 或 agree=false 的行
  3. ASR 缺席：lines.json 标了 ASR空/OCR空/需复核/长度差 的行
  4. 注释漏半句：yue 长度≥9 但只有 ≤1 条注释；重复 yue 注释不一致
  5. key.at 不在 zh（会被脚本自动降级，定稿者要知道）

输出：港剧工作区/<tag>/自检.md（清单）+ 自检.png（每条抽帧拼图，按序号）
"""
import argparse
import json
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

WORK = os.path.join(ROOT, "港剧工作区")
sys.path.insert(0, os.path.join(ROOT, "脚本", "粤字链", "四阶段"))
try:
    import src_config as CFG
except Exception:
    CFG = None

# 形近字：只列「文本上就可疑」的错字形式，以及文本无法区分、必须看图的 pairs。
# 正确写法（系/嗰/嘅/佢/咗/喺/嚟/咁/㗎/冇/唔）不要列，否则满屏都是标记 = 没筛。
CONFUSABLE = {
    # 文本无法区分，必须放大看图
    "門": "門(mun4) / 閂(saan1,下半有一横) —— 放大看门框下半",
    "閂": "閂(saan1) —— 确认门框下半确实有一横",
    "日": "日 / 曰 —— 字形接近，注意",
    "曰": "曰 / 日 —— 字形接近，注意",
    # 明确的错字形式（项目约定写法见括号）
    "係": "係 → 应写「系」(hai6)",
    "個": "個 → 应写「嗰」",
    "既": "既 → 多半是「嘅」误写",
    "咕": "咕 → 多半是「咗」误写",
    "佐": "佐 → 多半是「咗」误写",
    "咽": "咽 → 多半是「喺」误写",
    "條": "條 → 多半是「喺」误写",
    "嗪": "嗪 → 多半是「嚟」误写",
    "黎": "黎 → 多半是「嚟」误写",
    "泔": "泔 → 多半是「咁」误写",
    "喋": "喋 → 多半是「㗎」误写",
    "右": "右 → 多半是「冇」误写",
    "嗻": "嗻 → 注意是否「啫」",
}


def load(d, name):
    p = os.path.join(d, name)
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--asr", action="store_true", help="额外跑固定窗裸听（需 GPU）")
    ap.add_argument("--video", default="")
    args = ap.parse_args()

    d = os.path.join(WORK, args.tag)
    lines = load(d, "lines.json")
    final = load(d, "final.json")
    if not lines or not final:
        sys.exit("缺 lines.json 或 final.json")

    by_i = {x["i"]: x for x in final}
    start_by_i = {x["i"]: x.get("start", 0) for x in lines}   # 时间在 lines，不在 final
    issues = []          # (i, 类别, 说明)

    # 0. 🚨 漏字闸门（2026-11-25）：定稿字数显著少于画面 OCR = ASR 吞字，
    #    拼音必然缺失。这类行必须目视/重做，绝不能交付。
    line_by_i = {x["i"]: x for x in lines}
    for ln in final:
        src = line_by_i.get(ln["i"])
        if not src:
            continue
        ocr = re.sub(r"[，。！？、,.!?\s]", "", src.get("yue_ocr", ""))
        yue = re.sub(r"[，。！？、,.!?\s]", "", ln.get("yue", ""))
        if not ln.get("yue"):
            continue
        if len(ocr) >= 5 and len(yue) < len(ocr) * 0.85:
            issues.append((ln["i"], "漏字闸门",
                           f"画面{len(ocr)}字 定稿仅{len(yue)}字：{ocr[:24]} → {yue[:24]}"))

    # 1. 形近字
    for ln in final:
        hits = [(ch, CONFUSABLE[ch]) for ch in ln["yue"] if ch in CONFUSABLE]
        for ch, why in hits:
            issues.append((ln["i"], "形近字", f"{ch} — {why}"))

    # 2/3. 低置信 + ASR 标记
    for ln in lines:
        fl = "/".join(ln.get("flags") or [])
        if fl:
            issues.append((ln["i"], "ASR标记", fl))
        if ln.get("score", 1) < 0.80:
            issues.append((ln["i"], "低置信", f"OCR score={ln['score']:.2f}"))

    # 4. 注释漏半句 + 重复句注释不一致
    note_key = {}          # sig -> (序号, 注释内容)
    for ln in final:
        y, at = ln["yue"], ln["zh"]
        k = ln.get("key")
        n = (len(k) if isinstance(k, list) else (1 if k else 0)) + len(ln.get("gloss", []))
        if len(y) >= 9 and n <= 1:
            issues.append((ln["i"], "注释偏少", f"{len(y)}字仅{n}处注释"))
        sig = (y, at)
        notes = json.dumps({"key": k, "gloss": ln.get("gloss")}, ensure_ascii=False, sort_keys=True)
        if sig in note_key and note_key[sig][1] != notes:
            first = note_key[sig][0]
            issues.append((ln["i"], "注释不一致", f"与 #{first} 同句但注释不同"))
        note_key.setdefault(sig, (ln["i"], notes))
        ks = k if isinstance(k, list) else ([k] if k else [])
        for one in ks:
            if one.get("at") and one["at"] not in at:
                issues.append((ln["i"], "key失效", f"at「{one['at']}」不在 zh，会被降级"))

    # 可选：固定窗裸听复核
    if args.asr:
        if not args.video:
            sys.exit("--asr 需要 --video")
        import importlib.util
        spec = importlib.util.spec_from_file_location("tv_asr_win", os.path.join(ROOT, "脚本", "粤字链", "tv_asr_win.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        sys.argv = ["tv_asr_win", args.video, args.tag,
                    *[f"{by_i[i]['start']:.1f}-{by_i[i]['end']:.1f}"
                      for i, _, _ in issues if i in by_i]]
        m.main()
        issues.append((0, "ASR", "裸听结果见 港剧工作区/<tag>/asr_win.json"))

    # 报告
    uniq = {}
    for i, cat, why in issues:
        uniq.setdefault(i, []).append((cat, why))
    rp = os.path.join(d, "自检.md")
    with open(rp, "w", encoding="utf-8") as f:
        f.write(f"# {args.tag} 交付前自检\n\n共 {len(uniq)} 条需注意\n\n")
        f.write("| # | 起 | 粤语 | 普通话 | 问题 |\n|---|---|---|---|---|\n")
        for i in sorted(uniq):
            if i == 0:
                continue
            ln = by_i.get(i)
            if not ln:
                continue
            desc = "；".join(f"{c}:{w}" for c, w in uniq[i])
            f.write(f"| {i} | {start_by_i.get(i, 0):.2f} | {ln['yue']} | {ln['zh']} | {desc} |\n")
    print(f"[报告] {rp}  {len(uniq)} 条")

    # 拼图：每条抽 cue 起点+0.12s 的字幕带
    todo = [i for i in sorted(uniq) if i in by_i and i in start_by_i]
    video = args.video
    if not video:
        cands = [os.path.join(d, "clip.mp4"), os.path.join(WORK, "sample6", "clip.mp4")]
        video = next((p for p in cands if os.path.isfile(p)), "")
    if not video:
        print("[提示] 找不到视频，跳过抽帧拼图")
        return 0
    tmp = os.path.join(d, "zichk")
    os.makedirs(tmp, exist_ok=True)
    from PIL import Image, ImageDraw
    vf = CFG.crop_for(args.tag, 'crop=1120:100:80:600,scale=560:50') if CFG else 'crop=1120:100:80:600,scale=560:50'
    cells = []
    for i in todo:
        t = start_by_i[i] + 0.12
        p = os.path.join(tmp, f"c{i:03d}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video,
                        "-frames:v", "1", "-vf", vf, p],
                       check=False, capture_output=True)
        if os.path.isfile(p):
            cells.append((i, p))
    cols, cw, ch = 2, 560, 76
    rows = (len(cells) + cols - 1) // cols
    out = Image.new("RGB", (cols * cw, rows * ch), "white")
    dr = ImageDraw.Draw(out)
    for k, (i, p) in enumerate(cells):
        x, y = (k % cols) * cw, (k // cols) * ch
        dr.text((x + 4, y + 2), f"#{i} " + ";".join(c for c, _ in uniq[i]), fill="red")
        out.paste(Image.open(p), (x, y + 20))
    pp = os.path.join(d, "自检.png")
    out.save(pp)
    print(f"[拼图] {pp}  {out.size}  {len(cells)} 帧")
    return 0


if __name__ == "__main__":
    sys.exit(main())
