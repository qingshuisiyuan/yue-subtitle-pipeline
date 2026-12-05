# -*- coding: utf-8 -*-
"""固定 3 秒窗裸听：补回 VAD 并成长段（电话戏/独白）丢掉的对白。

用法：
  python tv_asr_win.py <video> <tag> 35-108 220-250 ...
默认**裸听**：不把 OCR 文本塞进提示词，实测塞了会把 ASR 带偏。
输出：港剧工作区/<tag>/asr_win.json
"""
import json
import os
import sys
import tempfile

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
from asr_yue import MODEL, Recognizer, extract_wav, read_wav  # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")
TMPROOT = os.path.join(ROOT, "港剧工作区", "tmp")   # 临时文件留在项目目录内
os.makedirs(TMPROOT, exist_ok=True)
WIN = 3.0


def main():
    av = sys.argv[1:]
    if len(av) < 3:
        raise SystemExit("用法: tv_asr_win.py <video> <tag> 起-止 [...]")
    video, tag = av[0], av[1]
    wins = []
    for s in av[2:]:
        a, b = s.split("-")
        wins.append((float(a), float(b)))

    d = os.path.join(WORK, tag)
    os.makedirs(d, exist_ok=True)
    tmp = os.path.join(TMPROOT, "tvwin_%d.wav" % os.getpid())
    extract_wav(video, tmp)
    wav, sr = read_wav(tmp)
    rec = Recognizer(MODEL, "")
    out_path = os.path.join(d, "asr_win.json")
    out = json.load(open(out_path, encoding="utf-8")) if os.path.isfile(out_path) else []
    seen = {(round(x["start"], 2), round(x["end"], 2)) for x in out}

    chunks = []
    for a, b in wins:
        t = a
        while t < b:
            e = min(t + WIN, b)
            if (round(t, 2), round(e, 2)) not in seen:
                chunks.append((t, e))
            t = e
    print(f"[重听] {len(chunks)} 窗 / {len(wins)} 区间", flush=True)
    for n, (a, b) in enumerate(chunks, 1):
        txt = rec(wav[int(a * sr):int(b * sr)]).strip()
        out.append({"start": round(a, 3), "end": round(b, 3), "text": txt})
        if n % 20 == 0:
            print(f"  {n}/{len(chunks)}", flush=True)
    out.sort(key=lambda x: x["start"])
    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    try:
        os.remove(tmp)
    except OSError:
        pass
    print(f"[完成] {len(out)} 窗 -> {out_path}")
    return 0


if __name__ == "__main__":
    from gpu_lock import gpu_lock, GpuBusyTimeout
    _tag = next((os.path.basename(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        with gpu_lock(_tag, need_mb=5500, note="ASR细听"):
            sys.exit(main())
    except GpuBusyTimeout as e:
        print(f"[gpu_lock] {e}", file=sys.stderr)
        sys.exit(3)
