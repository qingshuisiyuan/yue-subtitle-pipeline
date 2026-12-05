# -*- coding: utf-8 -*-
"""粤语字幕：Qwen3-ASR 分段识别 -> 合并成字幕条。

用法：
    python asr_yue.py 视频.mp4                       # 输出同名 .srt（草稿）
    python asr_yue.py 视频.mp4 --context "小青蛙,荷葉,部首"
    python asr_yue.py 视频.mp4 --max-chars 16

要点：
- 长音频整段喂给模型会「跑飞」（后半段开始重复、丢句），必须按静音切成 1~6 秒的小段，
  逐段识别，时间戳直接来自切分点，因此不会累积漂移。
- 用 --context 传本集专有词（角色名、生词），可明显减少同音错字。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import wave

import numpy as np
import torch

os.environ.setdefault("HF_HUB_OFFLINE", "1")
from transformers import AutoProcessor, Qwen3ASRForConditionalGeneration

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


MODEL = os.environ.get("QWEN_ASR_MODEL") or os.path.join(ROOT, "models", "Qwen3-ASR-1.7B-hf")
END_PUNCT = "。！？"
SPLIT_PUNCT = "，。！？、"


def extract_wav(video, path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-ac", "1", "-ar", "16000", "-vn", path],
                   check=True)


def read_wav(path):
    with wave.open(path, "rb") as f:
        sr = f.getframerate()
        wav = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return wav, sr


def split_on_silence(wav, sr, gap=0.30, min_len=0.35, max_len=6.0):
    hop = int(0.02 * sr)
    n = len(wav) // hop
    rms = np.array([np.sqrt((wav[i * hop:(i + 1) * hop] ** 2).mean()) for i in range(n)])
    db = 20 * np.log10(rms + 1e-8)
    voice = db > (np.percentile(db, 20) + 6)

    segs, i = [], 0
    while i < n:
        if voice[i]:
            j = i
            while j < n and (voice[j] or (j + 9 < n and voice[j:j + 9].any())):
                j += 1
            segs.append([i * hop / sr, j * hop / sr])
            i = j
        else:
            i += 1

    out = []
    for s, e in segs:
        if out and s - out[-1][1] < gap and e - out[-1][0] <= max_len:
            out[-1][1] = e
        else:
            out.append([s, e])
    return [x for x in out if x[1] - x[0] >= min_len]


class Recognizer:
    def __init__(self, model_path, context=""):
        self.processor = AutoProcessor.from_pretrained(model_path, local_files_only=True)
        self.model = Qwen3ASRForConditionalGeneration.from_pretrained(
            model_path, dtype=torch.bfloat16, device_map="cuda", local_files_only=True).eval()
        ctx = "請用香港粵語口語逐字轉寫，保留語氣詞與擬聲詞，輸出繁體字。"
        if context:
            ctx += "可能出現的詞：" + context + "。"
        self.ctx = ctx

    def __call__(self, audio):
        msgs = [{"role": "system", "content": [{"type": "text", "text": self.ctx}]},
                {"role": "user", "content": [{"type": "audio", "audio": audio}]}]
        inp = self.processor.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True,
                                                 return_dict=True, sampling_rate=16000)
        inp = {k: v.to("cuda") for k, v in inp.items() if hasattr(v, "to")}
        inp["input_features"] = inp["input_features"].to(torch.bfloat16)
        with torch.inference_mode():
            out = self.model.generate(**inp, max_new_tokens=220, do_sample=False)
        t = self.processor.batch_decode(out[:, inp["input_ids"].shape[1]:], skip_special_tokens=True)[0]
        return re.sub(r"^language \w+", "", t).replace("<asr_text>", "").replace("</asr_text>", "").strip()


def pack(segs, max_chars):
    """把碎句拼成字幕条：贪心合并，遇句末标点或超长就断开。"""
    lines = []
    cur = None
    for s in segs:
        if not s["text"]:
            continue
        if cur is None:
            cur = dict(s)
            continue
        joined = cur["text"] + s["text"]
        if len(joined) <= max_chars and s["start"] - cur["end"] < 0.8 and not cur["text"].endswith(tuple(END_PUNCT)):
            cur["text"] = joined
            cur["end"] = s["end"]
        else:
            lines.append(cur)
            cur = dict(s)
    if cur:
        lines.append(cur)
    return lines


def to_srt(lines, path):
    def ts(t):
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    blocks = [f"{i}\r\n{ts(c['start'])} --> {ts(c['end'])}\r\n{c['text']}\r\n" for i, c in enumerate(lines, 1)]
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\r\n".join(blocks))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--context", default="")
    ap.add_argument("--max-chars", type=int, default=16)
    ap.add_argument("--outdir", default=None)
    args = ap.parse_args()

    rec = Recognizer(MODEL, args.context)
    for v in args.videos:
        tmp = os.path.join(tempfile.gettempdir(), "asr_yue_%d.wav" % os.getpid())
        extract_wav(v, tmp)
        wav, sr = read_wav(tmp)
        segs = split_on_silence(wav, sr)
        res = []
        for a, b in segs:
            txt = rec(wav[int(a * sr): int(b * sr)])
            res.append({"start": round(a, 3), "end": round(b, 3), "text": txt})
        lines = pack(res, args.max_chars)
        outdir = args.outdir or os.path.dirname(os.path.abspath(v))
        out = os.path.join(outdir, os.path.splitext(os.path.basename(v))[0] + ".srt")
        to_srt(lines, out)
        os.remove(tmp)
        print(f"[完成] {len(segs)} 段 -> {len(lines)} 条  {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
