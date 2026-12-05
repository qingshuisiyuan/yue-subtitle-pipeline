# -*- coding: utf-8 -*-
"""新片源参数集中配置（模板）。

各流水线脚本统一从这里取 视频路径 / 字幕带 crop / sub-top / PlayRes，
避免在 eprun / sweep_frames / zoom_full / deliver / tv_check 里各自硬编码片源路径。
未在映射表中的 tag 一律回退到 DEFAULT_* 兜底值。

换片源只需在这里加 5 行映射，核心脚本零改动：
    VIDEO_MAP  = {'新片': '<mkv 路径>'}
    SRCDIR_MAP = {'新片': '<交付源片夹>'}
    BAND_MAP   = {'新片': (930, 1040)}   # 硬字幕带绝对 y（人工量一次）
    SUBTOP_MAP = {'新片': 930}           # = band 顶
    WH_MAP     = {'新片': (1920, 1080)}
    CROP_MAP   = {'新片': 'crop=1920:130:0:920,scale=1600:108:flags=lanczos'}
"""
import os, re, sys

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

# 片源根目录：换机器/换盘只改这一个环境变量，不必改脚本
#   set YUE_VIDEO_ROOT=D:/video
VIDEO_ROOT = os.environ.get('YUE_VIDEO_ROOT', 'D:/video')

# ---- 默认剧集（示例：720p，字幕带 609..695，按自己的片源修改）----
VDIR = os.environ.get('YUE_VIDEO_DIR', os.path.join(VIDEO_ROOT, '我的剧集') + '/')
EP = {f'剧{i:02d}': f'my_show_cantonese_EP{i:02d}.mkv' for i in range(1, 12)}

# ---- 整季剧集自动扫描（可选）----
# tag 以 SERIES_PREFIX 开头时，在 SERIES_ROOT 里按 EP 号自动找 mkv，
# 兼容 `EP08___xxx.mkv` 与 `139_...EP02...mkv` 两种命名：
#   set YUE_SERIES_ROOT=D:/video/我的剧集
#   set YUE_SERIES_PREFIX=剧
SERIES_ROOT = os.environ.get('YUE_SERIES_ROOT', '')
SERIES_PREFIX = os.environ.get('YUE_SERIES_PREFIX', '')

# ---- 单片登记（文件名无规律时用）----
VIDEO_MAP = {
    # '电影名': 'C:/videos/The Movie (1994) - 粤语字幕.mkv',
}
# 交付 COPY 的源片夹（ASS 放这里；MP4 放源片夹的 <集号>/ 子目录）
SRCDIR_MAP = {
    # '电影名': 'C:/videos/',
}
# 硬字幕带绝对 y（1080p）。OCR 用 --band；拼图/zoom crop 用；sub-top 取带顶。
BAND_MAP = {
    # '电影名': (930, 1040),
}
SUBTOP_MAP = {}          # 传给 tv_ass --sub-top（= band 顶，与 w/h 配套）
WH_MAP = {}              # tv_ass --w --h
# 拼图/zoom 抽帧裁剪（ffmpeg crop=w:h:x:y + scale），务必与字幕带一致
CROP_MAP = {}


def _scan_ep(root, ep):
    """在源片夹里按集号找 mkv，兼容 `EP08___xxx.mkv` 与 `139_...EP02...mkv` 两种命名。"""
    if not root or not os.path.isdir(root):
        return None
    pat = re.compile(rf'(?<![0-9])EP0*{ep}(?![0-9])', re.I)
    for fn in sorted(os.listdir(root)):
        if fn.lower().endswith('.mkv') and pat.search(fn):
            return os.path.join(root, fn)
    return None


def video_for(tag):
    """tag → 源片绝对路径。找不到返回 ''（调用方应报「该集源片已清理」而不是乱跑）。"""
    if tag in VIDEO_MAP:
        return VIDEO_MAP[tag]
    if tag in EP:
        return VDIR + EP[tag]
    m = re.search(r'(\d+)', tag)
    if not m:
        return ''
    if SERIES_ROOT and SERIES_PREFIX and tag.startswith(SERIES_PREFIX):
        return _scan_ep(SERIES_ROOT, int(m.group(1))) or ''
    # 剧系列旧写法（剧1 / 剧01）
    return VDIR + f'my_show_cantonese_EP{m.group(1)}.mkv'


def srcdir_for(tag):
    return SRCDIR_MAP.get(tag, VDIR)


def band_for(tag):
    return BAND_MAP.get(tag, (609, 695))


def subt_for(tag):
    return SUBTOP_MAP.get(tag, 609)


def wh_for(tag):
    return WH_MAP.get(tag, (1280, 720))


def crop_for(tag, default='crop=1240:100:20:605,scale=1600:128:flags=lanczos'):
    return CROP_MAP.get(tag, default)


def is_new(tag):
    return tag in VIDEO_MAP


def hwaccel_args(tag):
    """AV1 片源用 CUDA 硬解，避免 CPU libdav1d 逐帧解码极慢。"""
    return ['-hwaccel', 'cuda'] if is_new(tag) else []
