# -*- coding: utf-8 -*-
"""burn3.py —— SOP2 渲染：把 ass3.py 出的 ASS 烧进视频（NVENC，失败可用 --cpu 回退）。

复用 build_videos.ffmpeg_burn（含 Windows 中文路径的 ASCII 临时目录方案；
音轨 AAC 直接 copy 不重编）。

用法：
  python burn3.py <视频> <ass> <输出.mp4> [--cpu]
"""
import argparse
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

TMPROOT = os.path.join(ROOT, "_work", "tmp")   # 临时文件留在项目目录内
os.makedirs(TMPROOT, exist_ok=True)
sys.path.insert(0, ROOT)
from build_videos import ffmpeg_burn  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("ass")
    ap.add_argument("out")
    ap.add_argument("--cpu", action="store_true", help="强制 CPU libx264（默认 NVENC）")
    args = ap.parse_args()
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="assburn_", dir=TMPROOT) as td:
        ffmpeg_burn(args.video, args.ass, td, out, gpu=not args.cpu, aac=False)
    print(f"[完成] {os.path.getsize(out) / 1024 / 1024:.1f} MB -> {args.out}")
    return 0


if __name__ == "__main__":
    from gpu_lock import gpu_lock, GpuBusyTimeout
    _tag = next((os.path.basename(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        with gpu_lock(_tag, need_mb=1200, note="NVENC烧录"):
            sys.exit(main())
    except GpuBusyTimeout as e:
        print(f"[gpu_lock] {e}", file=sys.stderr)
        sys.exit(3)
