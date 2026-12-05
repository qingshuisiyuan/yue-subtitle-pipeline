# -*- coding: utf-8 -*-
"""对白识别：给 OCR 出来的硬字幕条补上「正确的粤语用字」。

为什么不用 OCR 的字：PP-OCR 的中文词表里根本没有 喺/嗰/佢/咩/嚟/搵 这些粤语字，
实测会把 喺認成咽、佢認成但/柜、咩直接丢字（连合成图都读不对，不是清晰度问题）。
于是分工：OCR 负责「什么时候出现、长什么样」，ASR 负责「到底讲的什么字」。

用法：
  python tv_asr.py <video> --tag 悠02
输出：
  港剧工作区/<tag>/asr.json   [{"start","end","text","dur"}]
"""
import argparse
import json
import os
import sys
import tempfile

import numpy as np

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
from asr_yue import MODEL, Recognizer, extract_wav, read_wav, split_on_silence  # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")
TMPROOT = os.path.join(ROOT, "港剧工作区", "tmp")   # 临时文件留在项目目录内
os.makedirs(TMPROOT, exist_ok=True)
MAX_SEG = 12.0     # 超过这个长度的段（多半是配乐/歌曲）不参与融合


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--context", default="")
    args = ap.parse_args()

    outdir = os.path.join(WORK, args.tag)
    os.makedirs(outdir, exist_ok=True)

    tmp = os.path.join(TMPROOT, f"tvasr_{os.getpid()}.wav")
    extract_wav(args.video, tmp)
    wav, sr = read_wav(tmp)
    segs = split_on_silence(wav, sr)
    print(f"[VAD] {len(segs)} 段，开始识别（{wav.shape[0] / sr:.0f}s 音频）", flush=True)

    rec = Recognizer(MODEL, args.context)
    out = []
    for i, (a, b) in enumerate(segs, 1):
        txt = rec(wav[int(a * sr): int(b * sr)]).strip()
        dur = b - a
        out.append({"start": round(a, 3), "end": round(b, 3),
                    "text": txt, "dur": round(dur, 2)})
        print(f"  [{i}/{len(segs)}] {a:7.2f}-{b:7.2f} ({dur:4.1f}s) {txt[:40]}", flush=True)

    os.remove(tmp)
    json.dump(out, open(os.path.join(outdir, "asr.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    long_segs = [s for s in out if s["dur"] > MAX_SEG]
    print(f"[完成] {len(out)} 段，其中 {len(long_segs)} 段过长（不参与融合） -> {outdir}\\asr.json")
    return 0


if __name__ == "__main__":
    from gpu_lock import gpu_lock, GpuBusyTimeout
    _tag = next((os.path.basename(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        with gpu_lock(_tag, need_mb=5500, note="ASR"):
            sys.exit(main())
    except GpuBusyTimeout as e:
        print(f"[gpu_lock] {e}", file=sys.stderr)
        sys.exit(3)
