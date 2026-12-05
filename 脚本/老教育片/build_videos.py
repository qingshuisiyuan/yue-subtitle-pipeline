# -*- coding: utf-8 -*-
"""
把两套 ASS 字幕分别烧录成 720p 硬字幕 MP4，输出到 港剧工作区/教育片/成品/。
（可用环境变量 YUE_EDU_ROOT / YUE_EDU_OUT 覆盖数据根与输出目录）

命名：NN_短名_广拼硬字幕.mp4 / NN_短名_粤拼硬字幕.mp4
用法：
  python build_videos.py                    # 补齐所有缺失的视频（跳过已存在）
  python build_videos.py 11 12              # 只做指定集
  python build_videos.py --scheme jyutping  # 只做某一套
  python build_videos.py --force            # 覆盖已存在
  python build_videos.py --dry-run          # 只列出将要生成的清单

要点：ffmpeg 的 subtitles 滤镜在 Windows 下对中文路径敏感，
故先把 ASS 复制到一个纯 ASCII 的临时目录，滤镜里用相对文件名引用。
"""
import argparse
import glob
import os
import re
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

EDU_ROOT = os.environ.get("YUE_EDU_ROOT", os.path.join(ROOT, "港剧工作区", "教育片"))
OUT_DIR = os.environ.get("YUE_EDU_OUT", os.path.join(EDU_ROOT, "成品"))
TMPROOT = os.path.join(ROOT, "港剧工作区", "tmp")   # 临时文件留在项目目录内
os.makedirs(TMPROOT, exist_ok=True)
JINXING = os.environ.get("YUE_EDU_JINXING", os.path.join(EDU_ROOT, "进行中"))
LIB_KEY = {"史": "學歷史", "初": "初小", "高": "高小"}
VIDEO_EXT = (".mp4", ".mkv", ".m4v", ".mov")
sys.path.insert(0, ROOT)
from check_av import describe as av_check  # noqa: E402  音画时长闸门
SCHEMES = {
    "gwping": ("广拼", "广拼版"),
    "jyutping": ("粤拼", "粤拼版"),
}
EP_RE = re.compile(r"^(\d{2})_.*?__\d+_\d+___(.+?)__")


def short_name_from_video(filename):
    """从片库视频名取作品短名，兼容 __标题__粵語_ / _标题__粵語_ / ___标题__粵語_ 等写法。"""
    base = os.path.splitext(os.path.basename(filename))[0]
    base = re.sub(r"^\d{2}_", "", base)
    m = re.search(r"_{1,2}粵語_$", base)
    if m:
        base = base[:m.start()]
    base = base.rstrip("_")
    # 初小/高小：「小三第一集_守株待兔」「小三_第二集_七步詩」「小四第一集___望天門山」
    m = re.search(r"小[一二三四五六七八九十]+_?第[一二三四五六七八九十]+集_?", base)
    if m:
        name = base[m.end():].strip("_")
    else:
        # 历史库：「第一集_孔子_粵語_」
        name = base.rsplit("_", 1)[-1].strip("_")
    return name or base[-12:]


def discover(tags=()):
    """返回 [(集号, 短名, 集目录, 主SRT路径, 视频路径, 音轨是否需转AAC), ...]"""
    eps = []
    if not os.path.isdir(JINXING):
        print(f"[跳过] 教育片数据目录不存在: {JINXING}", file=sys.stderr)
    else:
        for d in sorted(glob.glob(os.path.join(JINXING, "[0-9][0-9]_*"))):
            if not os.path.isdir(d):
                continue
            name = os.path.basename(d)
            m = EP_RE.match(name)
            if not m:
                print(f"[跳过] 目录名无法解析: {name}", file=sys.stderr)
                continue
            ep, short = m.group(1), m.group(2)
            srts = [p for p in glob.glob(os.path.join(d, "*.srt")) if "版" not in os.path.basename(p)]
            if not srts:
                print(f"[跳过] 没有主 SRT: {name}", file=sys.stderr)
                continue
            vids = [p for p in glob.glob(os.path.join(d, "*.mp4"))]
            eps.append((ep, short, d, srts[0], vids[0] if vids else None, False))
    # 带前缀 tag（初01 等）：从 进行中/<片库> 找 MKV/MP4，音轨 Opus 需转 AAC
    if tags and not os.path.isdir(JINXING):
        print(f"[跳过] 教育片数据目录不存在: {JINXING}", file=sys.stderr)
        return eps
    for tag in tags:
        m = re.match(r"^([史初高])(\d{2})$", tag)
        if not m:
            print(f"[跳过] tag 格式不对: {tag}", file=sys.stderr)
            continue
        prefix, num = m.group(1), m.group(2)
        hits = [d for d in os.listdir(JINXING)
                if LIB_KEY[prefix] in d and os.path.isdir(os.path.join(JINXING, d))]
        if len(hits) != 1:
            print(f"[跳过] {tag} 匹配片库异常: {hits}", file=sys.stderr)
            continue
        lib = os.path.join(JINXING, hits[0])
        srts = sorted(f for f in os.listdir(lib)
                      if f.startswith(num + "_") and f.lower().endswith(".srt")
                      and "版" not in f)
        vids = sorted(f for f in os.listdir(lib)
                      if f.startswith(num + "_") and f.lower().endswith(VIDEO_EXT))
        if len(srts) != 1 or len(vids) != 1:
            print(f"[跳过] {tag} 匹配到 {len(srts)} 个 SRT / {len(vids)} 个视频", file=sys.stderr)
            continue
        short = short_name_from_video(vids[0])
        eps.append((tag, short, lib, os.path.join(lib, srts[0]),
                    os.path.join(lib, vids[0]), True))
    return eps


def ffmpeg_burn(video, ass_src, tmpdir, out, gpu=True, aac=False):
    """把 ASS 烧进视频。ass_src 先复制到纯 ASCII 临时目录，滤镜用相对名。

    GPU=NVENC 只加速「编码」：解码与 libass 字幕滤镜仍在 CPU。
    实测 13 集 3 分钟片：CPU libx264 veryfast 11.1s / NVENC 4.6s（快 2.4x）。
    不要加 -hwaccel cuda！字幕滤镜要 CPU 帧，GPU↔CPU 来回搬运反而变 10.9s。
    """
    # 本函数用 cwd=tmpdir 执行 ffmpeg 让 libass 用相对名；所以输入视频必须绝对化，
    # 否则「中文相对路径」会在 tmpdir 下解析失败（Illegal byte sequence）。
    video = os.path.abspath(video)
    out = os.path.abspath(out)
    tmp_ass = os.path.join(tmpdir, "sub.ass")
    shutil.copyfile(ass_src, tmp_ass)
    vf = "subtitles=sub.ass:fontsdir=."
    if gpu:
        vcodec = ["-c:v", "h264_nvenc", "-preset", "p4",
                  "-rc", "vbr", "-b:v", "2M", "-maxrate", "3M", "-bufsize", "4M"]
    else:
        vcodec = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-i", video,
        "-vf", vf,
    ] + vcodec + [
        "-pix_fmt", "yuv420p",
    ] + (["-c:a", "aac", "-b:a", "128k"] if aac else ["-c:a", "copy"]) + [
        "-movflags", "+faststart",
        out,
    ]
    subprocess.run(cmd, check=True, cwd=tmpdir)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("eps", nargs="*", help="集号 11 12，或带前缀 tag 初01 初02；不填则全部老集")
    ap.add_argument("--scheme", choices=["both", "gwping", "jyutping"], default="both")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的成品")
    ap.add_argument("--cpu", action="store_true", help="强制用 CPU 编码（默认 NVENC）")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    schemes = list(SCHEMES) if args.scheme == "both" else [args.scheme]
    tmpdir = tempfile.mkdtemp(prefix="assburn_", dir=TMPROOT)
    tasks, errors = [], []

    try:
        tags = [e for e in args.eps if re.match(r"^[史初高]\d{2}$", e)]
        selected = list(args.eps)
        for ep, short, d, srt, video, aac in discover(tags):
            if selected and ep not in selected:
                continue
            if not video or not os.path.exists(video):
                errors.append(f"{ep}: 找不到原片视频")
                continue
            base = os.path.splitext(os.path.basename(srt))[0]
            ok_sync, sync_msg = av_check(video)
            if not ok_sync:
                print(f"[跳过] {ep} 片源音画不同步：{sync_msg}", file=sys.stderr)
                errors.append(f"{ep}: 片源音画不同步（{sync_msg}），已跳过；请换成正常片源后重跑")
                continue
            for sc in schemes:
                label, suffix = SCHEMES[sc]
                ass = os.path.join(d, f"{base}_{suffix}.ass")
                if not os.path.isfile(ass):
                    errors.append(f"{ep}: 找不到 {os.path.basename(ass)}")
                    continue
                out = os.path.join(OUT_DIR, f"{ep}_{short}_{label}硬字幕.mp4")
                if os.path.isfile(out) and not args.force and not args.dry_run:
                    print(f"[跳过] 已存在 {os.path.basename(out)}")
                    continue
                tasks.append((ep, label, video, ass, out, aac))

        if args.dry_run:
            for ep, label, video, ass, out, _aac in tasks:
                print(f"{ep} {label}: {os.path.basename(out)}")
            print(f"共 {len(tasks)} 个视频待生成")
            return 0 if tasks else 1

        done = 0
        for i, (ep, label, video, ass, out, aac) in enumerate(tasks, 1):
            print(f"[{i}/{len(tasks)}] {ep} {label} -> {os.path.basename(out)}", flush=True)
            try:
                ffmpeg_burn(video, ass, tmpdir, out, gpu=not args.cpu, aac=aac)
                mb = os.path.getsize(out) / 1024 / 1024
                print(f"    完成 {mb:.1f} MB", flush=True)
                done += 1
            except subprocess.CalledProcessError as e:
                errors.append(f"{ep} {label}: ffmpeg 失败 {e}")
                if os.path.exists(out):
                    os.remove(out)
        print(f"\n完成 {done}/{len(tasks)} 个视频")
        for e in errors:
            print(f"[错误] {e}", file=sys.stderr)
        return 0 if done == len(tasks) and not errors else 1
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
