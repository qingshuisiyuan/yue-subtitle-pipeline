# -*- coding: utf-8 -*-
"""音画时长体检（工作流第一道闸门，先于硬字幕识别）。

为什么要先查：片源一旦在中间插了「完全相同的静止帧」，画面（连同烧死的旧字幕）会被整体
推后，声音却照常走，于是全程 A/V 错位。这种片源 OCR 出来的硬字幕、ASR 出来的时间戳
全都不可用，所以必须最先拦住。

判据：|视频时长 − 音频真实时长| > 0.1s → 片源有问题，跳过该集，提示换片源。

音频「真实」时长＝解码后的采样数。不能信容器里的 duration：这些片的容器会把音频时长
补到与画面一致（04 原片标 180.14s，实际只有 174.45s 样本）。

用法：
  python check_av.py                 # 体检全部集
  python check_av.py 04 05           # 只体检指定集
  python check_av.py --file x.mp4    # 体检任意 mp4

被别处 import：
  from check_av import probe, TOL
"""
import argparse
import glob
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

TOL = 0.1          # 允许的音画时长差（秒）
SR = 8000          # 解码取样率，只为数长度，8k 足够
# 老教育片批量体检目录（新集请用 --file，或不填参数时在此目录扫描）
EDU_JINXING = os.environ.get("YUE_EDU_JINXING", os.path.join(ROOT, "港剧工作区", "教育片", "进行中"))


def video_duration(path):
    """视频时长：优先读视频流 duration；MKV 不写该字段，退回容器 duration。"""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=duration", "-of", "default=nw=1:nk=1", path],
        capture_output=True, text=True, encoding="utf-8", errors="ignore")
    try:
        return float(r.stdout.strip())
    except ValueError:
        pass
    # Matroska/MKV 通常不给单流 duration，容器 duration 即画面长度
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path],
        capture_output=True, text=True, encoding="utf-8", errors="ignore")
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def audio_duration(path):
    """解码整条音轨，按采样数算真实时长（容器 duration 可能是补过的假值）。"""
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0",
         "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
        capture_output=True)
    if r.returncode != 0 or not r.stdout:
        return None
    return len(r.stdout) / 2 / SR


def probe(path):
    """返回 (视频时长, 音频真实时长, 差值)；取不到返回 None。"""
    vd = video_duration(path)
    ad = audio_duration(path)
    if not vd or not ad:
        return None
    return vd, ad, vd - ad


def av_delta(path):
    res = probe(path)
    return None if not res else res[2]


def describe(path):
    """返回 (是否通过, 一句话说明)。"""
    res = probe(path)
    if not res:
        return False, "读不到时长"
    vd, ad, d = res
    if abs(d) <= TOL:
        return True, f"画面 {vd:.2f}s / 声音 {ad:.2f}s，差 {d:+.2f}s"
    if d > 0:
        return False, (f"画面 {vd:.2f}s / 声音 {ad:.2f}s，画面多 {d:.2f}s"
                       "（中段插了静止帧，画面连带旧字幕被推后）")
    return False, f"画面 {vd:.2f}s / 声音 {ad:.2f}s，画面少 {-d:.2f}s（画面缺帧）"


def ep_dirs(eps):
    out = []
    if not os.path.isdir(EDU_JINXING):
        return out
    for d in sorted(os.listdir(EDU_JINXING)):
        if not os.path.isdir(os.path.join(EDU_JINXING, d)):
            continue
        m = re.match(r"^(\d{2})_", d)
        if not m or (eps and m.group(1) not in eps):
            continue
        vids = sorted(glob.glob(os.path.join(EDU_JINXING, d, "*.mp4")))
        if vids:
            out.append((m.group(1), vids[0]))
    return out


def main():
    ap = argparse.ArgumentParser(description="音画时长体检：差 > 0.1s 即判片源有问题")
    ap.add_argument("eps", nargs="*", help="集号，如 04；留空=全部")
    ap.add_argument("--file", help="直接体检单个 mp4")
    args = ap.parse_args()

    if args.file:
        ok, msg = describe(args.file)
        print(("OK  " if ok else "!!  ") + os.path.basename(args.file) + "  " + msg)
        return 0 if ok else 1

    targets = ep_dirs(set(args.eps))
    if not targets:
        print(f"没找到含 mp4 的集目录（扫描: {EDU_JINXING}；单文件请用 --file）")
        return 1

    bad = []
    for ep, path in targets:
        ok, msg = describe(path)
        print(("OK  " if ok else "!!  ") + f"[{ep}] " + msg)
        if not ok:
            bad.append(ep)

    print()
    if not bad:
        print(f"全部 {len(targets)} 集音画时长差 ≤ {TOL}s，可以开工。")
        return 0

    print(f"片源异常 {len(bad)} 集：{'、'.join(bad)}")
    print("→ 这几集请先换成正常的片源（音画同步的原始 mp4），别继续做字幕：")
    print("  片源不对，OCR 出来的硬字幕和 ASR 的时间戳都不可用。")
    print("  换好后再跑一遍 `python check_av.py` 确认通过。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
