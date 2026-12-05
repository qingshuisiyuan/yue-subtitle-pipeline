# -*- coding: utf-8 -*-
"""把装配好的 ASS 烧进片子里（NVENC 编码，字幕滤镜仍在 CPU）。

Windows 下 ffmpeg 的 subtitles 滤镜对中文路径敏感，先把 ASS 复制到纯 ASCII 临时目录，
滤镜里只写相对文件名。

用法：
  python tv_build.py 悠02 --video 片.mp4 [--force] [--cpu]
输出：
  港剧工作区/<tag>/悠02_广拼硬字幕.mp4 / 悠02_粤拼硬字幕.mp4
"""
import argparse
import os
import shutil
import subprocess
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

WORK = os.path.join(ROOT, "港剧工作区")
SCHEMES = {"gwping": "广拼", "jyutping": "粤拼"}


def burn(video, ass, out, gpu=True, aac=False):
    tmp = tempfile.mkdtemp(prefix="tvburn_")
    try:
        shutil.copyfile(ass, os.path.join(tmp, "sub.ass"))
        if gpu:
            vcodec = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr",
                      "-b:v", "2M", "-maxrate", "3M", "-bufsize", "4M"]
        else:
            vcodec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
        video = os.path.abspath(video)
        out = os.path.abspath(out)
        # AV1 片源用 CUDA 硬解，避免 CPU libdav1d 逐帧解码拖慢压制
        dec = ["-hwaccel", "cuda"] if video.lower().endswith(".mkv") else []
        cmd = (["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y"] + dec + ["-i", video,
                "-vf", "subtitles=sub.ass:fontsdir=."] + vcodec + ["-pix_fmt", "yuv420p"] +
               (["-c:a", "aac", "-b:a", "128k"] if aac else ["-c:a", "copy"]) +
               ["-movflags", "+faststart", out])
        subprocess.run(cmd, check=True, cwd=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--video", required=True)
    ap.add_argument("--scheme", choices=["both", "gwping", "jyutping"], default="both")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args()

    d = os.path.join(WORK, args.tag)
    aac = not args.video.lower().endswith(".mp4")
    schemes = list(SCHEMES) if args.scheme == "both" else [args.scheme]
    for sc in schemes:
        label = SCHEMES[sc]
        ass = os.path.join(d, f"{args.tag}_{label}版.ass")
        out = os.path.join(d, f"{args.tag}_{label}硬字幕.mp4")
        if not os.path.isfile(ass):
            print(f"[跳过] 没有 {os.path.basename(ass)}", file=sys.stderr)
            continue
        if os.path.isfile(out) and not args.force:
            print(f"[跳过] 已存在 {os.path.basename(out)}")
            continue
        print(f"[烧录] {label} -> {os.path.basename(out)}", flush=True)
        burn(args.video, ass, out, gpu=not args.cpu, aac=aac)
        print(f"    完成 {os.path.getsize(out) / 1048576:.1f} MB", flush=True)
    return 0


if __name__ == "__main__":
    from gpu_lock import gpu_lock, GpuBusyTimeout
    _tag = next((os.path.basename(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        with gpu_lock(_tag, need_mb=1200, note="NVENC压制"):
            sys.exit(main())
    except GpuBusyTimeout as e:
        print(f"[gpu_lock] {e}", file=sys.stderr)
        sys.exit(3)
