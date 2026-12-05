# -*- coding: utf-8 -*-
"""疑难字放大：对指定行抽帧，出左半/右半两张大图（crop 半宽放大到 1600 宽）。
用法: python zoom_frames.py 悫04 3 7 57 ...
输出: audit/zoom_<id>_L.png / _R.png
"""
import json, os, sys, subprocess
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

sys.path.insert(0, ROOT)
WORK = os.path.join(ROOT, "港剧工作区")
import src_config as CFG   # 片源路径统一从 脚本/公共/src_config.py 取

def grab(video, t, half, p):
    x = 20 if half == 'L' else 640
    if not os.path.isfile(p):
        subprocess.run(['ffmpeg','-v','error','-y','-ss',f'{t:.2f}','-i',video,
                        '-frames:v','1','-vf',f'crop=620:100:{x}:605,scale=1600:258:flags=lanczos',p],
                       capture_output=True)

def main():
    tag = sys.argv[1]; ids = [int(x) for x in sys.argv[2:]]
    d = os.path.join(WORK, tag)
    L = {x['i']:x for x in json.load(open(os.path.join(d,'lines.json'),encoding='utf-8'))}
    out = os.path.join(d,'audit'); os.makedirs(out,exist_ok=True)
    video = CFG.video_for(tag)
    jobs = []
    for i in ids:
        t = (L[i]['start']+L[i]['end'])/2
        jobs.append((video, t, 'L', os.path.join(out,f'zoom_{i:04d}_L.png')))
        jobs.append((video, t, 'R', os.path.join(out,f'zoom_{i:04d}_R.png')))
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: grab(*j), jobs))
    print(f"[zoom] {len(jobs)} 张")

if __name__=='__main__':
    main()
