# -*- coding: utf-8 -*-
"""通用交付: python deliver.py <tag>（复制两版 MP4/ASS、时长核对、8 张抽帧）"""
import json, os, re, shutil, subprocess, sys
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
OUT = os.path.join(ROOT, '成品粤语字幕')
tag = sys.argv[1]
SRC = CFG.srcdir_for(tag)
V = CFG.video_for(tag)
WK = os.path.join(WORK, tag)
for ver in ('广拼','粤拼'):
    f = f'{tag}_{ver}硬字幕.mp4'
    shutil.copy2(os.path.join(WK,f), os.path.join(OUT,f))
    print(f, round(os.path.getsize(os.path.join(OUT,f))/1e6,1), 'MB -> 成品粤语字幕/')
def dur(p):
    r = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','json',p], capture_output=True, text=True)
    return float(json.loads(r.stdout)['format']['duration'])
d1, d0 = dur(os.path.join(OUT,f'{tag}_广拼硬字幕.mp4')), dur(V)
print(f'时长 成品={d1:.3f} 原片={d0:.3f} 差={d1-d0:+.3f}s')
L = {x['i']:x for x in json.load(open(os.path.join(WK,'lines.json'),encoding='utf-8'))}
ids = [i for i in (1, len(L)//4, len(L)//2, len(L)-5) if i in L]
tmp = os.path.join(ROOT,'港剧工作区','tmp',tag+'_check'); os.makedirs(tmp,exist_ok=True)
# 成品是 H.264，-ss 前置即可秒取，无需硬解（硬解初始化反而更慢）。
# 每帧打印进度：抽帧环节若静默，用户会以为卡死。
n_frames = len(ids) * 2
print(f'[抽帧] 开始 {n_frames} 张成品验收帧...', flush=True)
done = 0
for i in ids:
    t = (L[i]['start']+L[i]['end'])/2
    for ver in ('广拼','粤拼'):
        o = os.path.join(tmp, f'{i}_{ver}.png')
        subprocess.run(['ffmpeg','-v','error','-y','-ss',f'{t:.2f}','-i',os.path.join(OUT,f'{tag}_{ver}硬字幕.mp4'),'-frames:v','1',o], capture_output=True)
        done += 1
        print(f'[抽帧] {done}/{n_frames} {os.path.basename(o)} ' + ('OK' if os.path.isfile(o) else 'FAIL'), flush=True)
for ver in ('广拼','粤拼'):
    f = f'{tag}_{ver}版.ass'
    shutil.copy2(os.path.join(WK,f), os.path.join(SRC,f))
    print('ASS 复制', f, '-> 源片夹')
print('DONE')
