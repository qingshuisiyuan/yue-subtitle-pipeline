# -*- coding: utf-8 -*-
"""硬字幕 OCR：从「已经烧死粤语硬字幕」的片源里抽出带时间的粤语行。

这次 OCR 是唯一的文本来源（没有 ASR 兜底），所以做了五件事：
  1) 先探字幕带（y 范围），只裁这一条，避免画面里的招牌字混进来；
  2) 逐帧算「近白像素掩膜」有没有变，没变就复用上一次结果 —— 只占一成帧要真 OCR；
  3) 每隔 1.3 秒强制重认一次，防止字幕换了但掩膜差得太小被漏掉；
  4) 同一句的多帧结果按「相似即同条」归并 + 逐字投票，认错的字被投掉；
  5) det 出的框再做一次 rec（2 倍放大），两次结果不一致的标成待复核。

用法：
  python tv_ocr.py <video> --tag 悠02 [--start 0 --dur 300] [--fps 6]
输出：
  港剧工作区/<tag>/cues.json   [{"start","end","text","score","agree","white","frames"}]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

import cv2
import numpy as np
import torch

os.add_dll_directory(os.path.join(os.path.dirname(torch.__file__), "lib"))
from PIL import Image  # noqa: E402
from rapidocr_onnxruntime import RapidOCR  # noqa: E402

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
TMPROOT = os.path.join(ROOT, "港剧工作区", "tmp")   # 临时文件留在项目目录内
os.makedirs(TMPROOT, exist_ok=True)
MIN_SCORE = 0.55
MIN_WHITE = 0.05     # 硬字幕的白字像素占比（叠在亮背景上时会掉到 0.1）
DIFF_TH = 0.006      # 白字掩膜平均差：跟「上一次真认过的那帧」比，慢慢淡入也能发现
FORCE_EVERY = 8      # 最多每隔这么多帧强制重认一次
MIN_CUE = 0.28
BLANK_BRIDGE = 0.45  # 空档短于此值 → 并进上一句（闪一下不算消失）
_LOCAL = threading.local()


def engine():
    """det 必须把 limit_type 设成 max：默认按短边缩到 736，会把 1280×86 的
    字幕带放大成 9000+ 宽，单帧从 80ms 涨到 290ms。

    rec 换成繁体（chinese_cht）模型：内置的 ch_PP-OCRv4 词表没有粤语虚词，
    喺→咽、佢→但、咩→丢字，连合成图都读不对，不是清晰度问题。

    每个线程独享一个 RapidOCR 实例：OCR 只占部分 GPU，2–3 路并发可提速；
    ONNX 的 InferenceSession 跨线程共用不安全，故用 thread-local。"""
    e = getattr(_LOCAL, "eng", None)
    if e is None:
        cht = os.path.join(WORK, "models", "cht_rec.onnx")
        kw = dict(det_use_cuda=True, cls_use_cuda=True, rec_use_cuda=True,
                  det_limit_type="max", det_limit_side_len=1280)
        if os.path.isfile(cht):
            kw["rec_model_path"] = cht
        else:
            print("[警告] 没找到繁体 rec 模型，退回内置模型（粤语字会认错）", file=sys.stderr)
        e = RapidOCR(**kw)
        _LOCAL.eng = e
    return e


def run(cmd):
    return subprocess.run(cmd, check=True, capture_output=True)


def has_cjk(s):
    return bool(re.search(r"[\u3400-\u9fff]", s))


# ------------------------------------------------------------------ 字幕带探测
def ocr_blocks(img_rgb):
    """返回 [(text, score, x0, y0, x1, y1, white, alt)]，坐标是原图坐标。"""
    h, w = img_rgb.shape[:2]
    res, _ = engine()(img_rgb, use_cls=False)
    out = []
    for box, text, score in (res or []):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x0, x1, y0, y1 = int(min(xs)), int(max(xs)), int(min(ys)), int(max(ys))
        text = text.strip()
        if not text:
            continue
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(w - 1, x1), min(h - 1, y1)
        sub = img_rgb[y0:y1 + 1, x0:x1 + 1]
        if sub.size:
            wi = sub.reshape(-1, 3)
            white = float(((wi.min(axis=1) > 185) & (wi.max(axis=1) > 200)).mean())
        else:
            white = 0.0
        # 同一个框再 rec 一次（放大 2 倍、不跑 det），和 det+rec 的结果互相校验
        alt, alt_s = "", 0.0
        crop = img_rgb[y0:y1 + 1, x0:x1 + 1]
        if crop.size and has_cjk(text):
            big = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            big = cv2.copyMakeBorder(big, 16, 16, 16, 16, cv2.BORDER_REPLICATE)
            r2, _ = engine()(big, use_det=False, use_cls=False)
            if r2:
                alt, alt_s = r2[0][0].strip(), float(r2[0][1])
                if alt_s > score + 0.02:
                    text, score = alt, alt_s
        out.append((text, float(score), x0, y0, x1, y1, white, alt))
    return out


def probe_band(video, dur):
    """抽 12 帧，OCR 画面下 40%，用命中的文字块推出字幕带。"""
    ys = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(12):
            t = dur * (i + 0.5) / 12
            p = os.path.join(tmp, f"p{i}.jpg")
            run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", video,
                 "-frames:v", "1", "-q:v", "2", p])
            img = np.array(Image.open(p).convert("RGB"))
            h, w = img.shape[:2]
            top = int(h * 0.60)
            for text, score, x0, y0, x1, y1, white, _alt in ocr_blocks(img[top:]):
                cx = (x0 + x1) / 2
                if score < MIN_SCORE or white < MIN_WHITE or not has_cjk(text):
                    continue
                if not (0.10 * w < cx < 0.90 * w) or len(text) < 2:
                    continue
                ys.append((y0 + top, y1 + top))
    if len(ys) < 3:
        print("[警告] 字幕带探测命中太少，用默认 82%~95%", file=sys.stderr)
        return int(720 * 0.82), int(720 * 0.95)
    a = np.array(ys)
    top = int(np.percentile(a[:, 0], 5)) - 18      # 留够上下边，别把字头字脚裁掉
    bot = int(np.percentile(a[:, 1], 95)) + 18
    if bot - top < 60:                             # 单行字矮，也要保证 60px 高
        mid = (top + bot) // 2
        top, bot = mid - 30, mid + 30
    return max(0, top), bot


# ------------------------------------------------------------------ 抽帧 + 识别
def extract(video, fps, band, tmpdir, start, dur):
    top, bot = band
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", video]
    if dur:
        cmd += ["-t", str(dur)]
    cmd += ["-vf", f"fps={fps},crop=iw:{bot - top}:0:{top}",
            "-q:v", "2", os.path.join(tmpdir, "f_%05d.jpg")]
    run(cmd)
    return sorted(f for f in os.listdir(tmpdir) if f.startswith("f_"))


def frame_text(path):
    img = np.array(Image.open(path).convert("RGB"))
    w = img.shape[1]
    blocks = []
    for text, score, x0, y0, x1, y1, white, alt in ocr_blocks(img):
        if score < MIN_SCORE or white < MIN_WHITE or not has_cjk(text):
            continue
        cx = (x0 + x1) / 2
        if not (0.10 * w < cx < 0.90 * w):
            continue
        blocks.append((y0, x0, text, score, white, alt))
    if not blocks:
        return {"text": "", "score": 0.0, "y": 0, "white": 0.0, "agree": True}
    blocks.sort()
    text = "".join(b[2] for b in blocks)
    # 两次识别（det 框内 vs det+rec）一致才算没疑问
    agree = all(b[5] == "" or to_simplified(b[5]) == to_simplified(b[2])
                for b in blocks)
    return {"text": text, "score": min(b[3] for b in blocks),
            "y": int(min(b[0] for b in blocks)),
            "white": float(np.mean([b[4] for b in blocks])), "agree": agree}


def white_sig(path):
    """只取「近白像素」的二值掩膜：背景在动也不影响，字幕一变掩膜就变。"""
    im = np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)
    mask = ((im.min(axis=2) > 190) & (im.max(axis=2) > 205)).astype(np.uint8) * 255
    small = Image.fromarray(mask).resize((160, 20), Image.BILINEAR)
    return np.asarray(small, dtype=np.float32) / 255.0


# ------------------------------------------------------------------ 文本清理
FIX = [
    (r"我既(?=[\u4e00-\u9fff])", "我嘅"),
    (r"你既(?=[\u4e00-\u9fff])", "你嘅"),
    (r"佢既(?=[\u4e00-\u9fff])", "佢嘅"),
    (r"(?<=[呢嗰咁點点])既(?=[\u4e00-\u9fff])", "嘅"),
    (r"(?<=[佢我你])地(?=[\u4e00-\u9fff])", "哋"),
]
_CC = None


def clean(text):
    text = re.sub(r"\s+", " ", text.strip())
    for pat, rep in FIX:
        text = re.sub(pat, rep, text)
    return text


def to_simplified(text):
    global _CC
    try:
        if _CC is None:
            from opencc import OpenCC
            _CC = OpenCC("t2s")
        return _CC.convert(text)
    except Exception:
        return text


def edit1(a, b):
    """长度差 ≤1 且编辑距离 ≤1。"""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(s) and s[i] == l[i]:
        i += 1
    return s[i:] == l[i + 1:]


def majority(texts, scores):
    """同一条里多帧结果投票：票数优先，票数相同取平均分高的。"""
    if not texts:
        return ""
    cnt = Counter(texts)
    best, best_key = texts[0], (-1, -1.0)
    for t, c in cnt.items():
        sc = float(np.mean([s for tt, s in zip(texts, scores) if tt == t]))
        if (c, sc) > best_key:
            best, best_key = t, (c, sc)
    return best


# ------------------------------------------------------------------ 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--dur", type=float, default=0.0)
    ap.add_argument("--fps", type=float, default=6.0)
    ap.add_argument("--workers", type=int, default=1,
                    help="OCR 并发线程数（GPU 有余量时 2–3，默认 1）")
    ap.add_argument("--band", default="", help="手动指定 top,bot")
    args = ap.parse_args()

    outdir = os.path.join(WORK, args.tag)
    os.makedirs(outdir, exist_ok=True)

    total = args.dur or 0
    if not total:
        p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", args.video])
        total = float(p.stdout.decode().strip())

    band = (tuple(int(x) for x in args.band.split(",")) if args.band
            else probe_band(args.video, total))
    print(f"[字幕带] y={band[0]}..{band[1]}  时长 {total:.1f}s  fps={args.fps}", flush=True)

    # 任务进行中禁止批量删除（2026-12-04 用户定稿）：抽帧目录保留在 港剧工作区/tmp/，
    # TemporaryDirectory 退出时会一次删上万帧，可能触发沙箱批量删除拦截导致进程退出。
    tmp = tempfile.mkdtemp(dir=TMPROOT)
    print(f"[tmp] OCR 抽帧目录 {tmp}（收尾统一清理）", flush=True)
    names = extract(args.video, args.fps, band, tmp, args.start, args.dur)
    print(f"[抽帧] {len(names)} 帧", flush=True)
    # 阶段一：只用白字掩膜判定哪些帧要真 OCR（纯 CPU）。
    # 判定只依赖「上次真认过的那帧」的签名，不依赖 OCR 结果，所以可以
    # 先把待认帧全挑出来，再并发认，最后按原序回填 —— 结果与串行一致。
    need, todo = [], []
    prev_sig, last_ocr = None, -999
    for i, n in enumerate(names):
        sig = white_sig(os.path.join(tmp, n))
        changed = prev_sig is None or np.abs(sig - prev_sig).mean() >= DIFF_TH
        if changed or i - last_ocr >= FORCE_EVERY:
            need.append(True)
            todo.append(i)
            last_ocr = i
            prev_sig = sig      # 参照帧换成当前帧，淡入累积差才不会被吃掉
        else:
            need.append(False)

    # 阶段二：并发认字
    found = {}
    n_ocr = len(todo)
    print(f"[识别] 实际 OCR {n_ocr}/{len(names)} 帧（{100 * n_ocr / max(1, len(names)):.0f}%）"
          f"  workers={args.workers}", flush=True)
    if args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(frame_text, os.path.join(tmp, names[i])): i for i in todo}
            for done, f in enumerate(as_completed(futs), 1):
                found[futs[f]] = f.result()
                if done % 100 == 0:
                    print(f"  {done}/{n_ocr}", flush=True)
    else:
        for i in todo:
            found[i] = frame_text(os.path.join(tmp, names[i]))

    rows = []
    prev = {"text": "", "score": 0.0, "y": 0, "white": 0.0, "agree": True}
    for i in range(len(names)):
        cur = found[i] if need[i] else prev
        rows.append({"t": i / args.fps, **cur})
        prev = cur

    # 1) 相邻帧归并成「运行段」：相似即同一条（容 1 字差异）
    runs = []
    for r in rows:
        if runs and edit1(runs[-1]["texts"][-1], r["text"]):
            runs[-1]["texts"].append(r["text"])
            runs[-1]["scores"].append(r["score"])
            runs[-1]["agree"] &= r["agree"]
            runs[-1]["end"] = r["t"] + 1 / args.fps
            runs[-1]["frames"] += 1
        else:
            runs.append({"texts": [r["text"]], "scores": [r["score"]],
                         "start": r["t"], "end": r["t"] + 1 / args.fps,
                         "frames": 1, "y": r["y"], "agree": r["agree"]})

    # 2) 空档短于 BLANK_BRIDGE 的并进上一句；空档长的就断条
    merged = []
    for ru in runs:
        blank = not ru["texts"][0] or not has_cjk(ru["texts"][0])
        if blank:
            if merged and ru["end"] - ru["start"] <= BLANK_BRIDGE:
                merged[-1]["end"] = ru["end"]
            continue
        if merged and edit1(merged[-1]["texts"][0], ru["texts"][0]) \
                and ru["start"] - merged[-1]["end"] <= 0.35:
            merged[-1]["texts"] += ru["texts"]
            merged[-1]["scores"] += ru["scores"]
            merged[-1]["agree"] &= ru["agree"]
            merged[-1]["end"] = ru["end"]
            merged[-1]["frames"] += ru["frames"]
            continue
        merged.append(ru)

    cues = []
    for ru in merged:
        text = clean(to_simplified(majority(ru["texts"], ru["scores"])))
        if not text:
            continue
        cues.append({"start": round(ru["start"], 3), "end": round(ru["end"], 3),
                     "text": text, "score": round(float(np.mean(ru["scores"])), 2),
                     "agree": bool(ru["agree"]), "y": ru["y"], "frames": ru["frames"]})

    # 3) 太短的孤立条丢掉（fade/闪帧），并顺手收掉重叠
    kept = []
    for c in cues:
        if c["end"] - c["start"] < MIN_CUE:
            continue
        if kept and c["start"] < kept[-1]["end"] - 0.02:
            c["start"] = kept[-1]["end"]
        if c["end"] - c["start"] < 0.1:
            continue
        kept.append(c)

    json.dump(kept, open(os.path.join(outdir, "cues.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    low = [c for c in kept if c["score"] < 0.80 or not c["agree"]]
    print(f"[完成] {len(kept)} 条  待复核 {len(low)} 条 -> {outdir}\\cues.json", flush=True)
    for c in kept[:15]:
        flag = "" if c["score"] >= 0.80 and c["agree"] else " *"
        print(f"  {c['start']:7.2f}-{c['end']:7.2f} ({c['score']:.2f}) {c['text']}{flag}")
    if len(kept) > 15:
        print(f"  ... 共 {len(kept)} 条")
    return 0


if __name__ == "__main__":
    from gpu_lock import gpu_lock, GpuBusyTimeout
    _tag = next((os.path.basename(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        with gpu_lock(_tag, need_mb=3000, note="OCR"):
            sys.exit(main())
    except GpuBusyTimeout as e:
        print(f"[gpu_lock] {e}", file=sys.stderr)
        sys.exit(3)
