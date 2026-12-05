# -*- coding: utf-8 -*-
"""P1: 每行一张整条字幕带放大图（替代 L/R 两半图，图数减半）。
用法: python zoom_full.py <tag> <行号...>  或  python zoom_full.py <tag> $(cat zoom_lines.txt)
输出 audit/zoomfull_<4位行号>.png（1600x128，字幕带 1240:100:20:605）。
"""
import os, sys, json, subprocess
from concurrent.futures import ThreadPoolExecutor
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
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

TV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TV)
import src_config as CFG
WORK = os.path.join(ROOT, '港剧工作区')
tag = sys.argv[1]; ids = [int(x) for x in sys.argv[2:]]
d = os.path.join(WORK, tag); out = os.path.join(d, 'audit'); os.makedirs(out, exist_ok=True)
L = {x['i']: x for x in json.load(open(os.path.join(d, 'lines.json'), encoding='utf-8'))}
video = CFG.video_for(tag)
crop = CFG.crop_for(tag)
hw = CFG.hwaccel_args(tag)
def grab(i):
    p = os.path.join(out, f'zoomfull_{i:04d}.png')
    if not os.path.isfile(p):
        x = L[i]; t = (x['start'] + x['end']) / 2
        subprocess.run(['ffmpeg','-v','error','-y'] + hw + ['-ss',f'{t:.2f}','-i',video,
                        '-frames:v','1','-vf',crop,p],
                       capture_output=True)
    return p
print(f'[zoom_full] 抽帧 {len(ids)} 张（8 线程 CUDA 硬解）...', flush=True)
with ThreadPoolExecutor(8) as ex:
    for k, p in enumerate(ex.map(grab, ids), 1):
        if k % 20 == 0 or k == len(ids):
            print(f'[zoom_full] {k}/{len(ids)}', flush=True)
print(f'[zoom_full] {len(ids)} 张 -> {out}/zoomfull_*.png')