# -*- coding: utf-8 -*-
"""定稿前画面拼图：抽指定行的画面字幕带，拼图供助手目视核对画面真值。
用法: python sweep_frames.py 悫04 3 4 7 ...   (行号任意多，一般喂 triage 的 look_lines.txt)
输出: 港剧工作区/<tag>/audit/scan_<起行号>.png  每图 10 格
"""
import json, os, sys, subprocess
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw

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
TV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TV)
import src_config as CFG
WORK = os.path.join(ROOT, "港剧工作区")

def grab(video, t, p, crop, hw):
    if not os.path.isfile(p):
        subprocess.run(['ffmpeg','-v','error','-y'] + hw + ['-ss',f'{t:.2f}','-i',video,
                        '-frames:v','1','-vf',crop,p],
                       capture_output=True)

def main():
    tag = sys.argv[1]; ids = [int(x) for x in sys.argv[2:]]
    d = os.path.join(WORK, tag)
    L = {x['i']:x for x in json.load(open(os.path.join(d,'lines.json'),encoding='utf-8'))}
    out = os.path.join(d,'audit'); os.makedirs(out,exist_ok=True)
    tmp = os.path.join(out,'_frames'); os.makedirs(tmp,exist_ok=True)
    video = CFG.video_for(tag)
    crop = CFG.crop_for(tag)
    hw = CFG.hwaccel_args(tag)
    jobs = []
    for i in ids:
        ln = L[i]; t = (ln['start']+ln['end'])/2
        p = os.path.join(tmp,f'{i:04d}.png')
        jobs.append((i,t,p))
    n = len(jobs)
    print(f'[sweep] 抽帧 {n} 张（多线程 CUDA 硬解）...', flush=True)
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: grab(video,j[1],j[2],crop,hw), jobs))
    cw,ch,per = 1600,160,10   # 10行/图：行像素与 6行/图 相同(帧带1600x128)，图数少 40%
    total = (n + per - 1) // per
    print(f'[sweep] 拼图 {total} 张（PIL 单线程，CPU 占用低属正常）...', flush=True)
    for g in range(0,n,per):
        chunk = jobs[g:g+per]
        img = Image.new('RGB',(cw,len(chunk)*ch),'white'); imgdrv = ImageDraw.Draw(img)
        for k,(i,t,p) in enumerate(chunk):
            yy = k*ch
            fp = Image.open(p) if os.path.isfile(p) else Image.new('RGB',(cw,ch-32),'black')
            img.paste(fp,(0,yy+20))
            imgdrv.rectangle((0,yy,cw,yy+20),fill='black')
            o = L[i].get('yue_ocr',''); f = L[i].get('yue','')
            imgdrv.text((4,yy+3),f"#{i} t={t:.1f} OCR[{o}] FUSE[{f}]",fill='yellow')
        op = os.path.join(out,f'scan_{chunk[0][0]:04d}.png')
        img.save(op)
        done = g // per + 1
        if done % 20 == 0 or done == total:
            print(f'[sweep] 拼图 {done}/{total}', flush=True)

if __name__=='__main__':
    main()
