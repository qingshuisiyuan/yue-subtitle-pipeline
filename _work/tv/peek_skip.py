# -*- coding: utf-8 -*-
"""抽帧确认 skip 候选段：python peek_skip.py <tag> <行号...>
按行中点抽字幕带，拼一张图 港剧工作区/<tag>/skipcheck.png（每行 160px 高，12 行/图，多图自动分卷）。"""
import json, os, sys, subprocess
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT,'港剧工作区')
sys.path.insert(0, os.path.join(ROOT,'_work','tv'))
import src_config as CFG
def grab(video,t,p,crop):
    if not os.path.isfile(p):
        subprocess.run(['ffmpeg','-v','error','-y','-ss',f'{t:.2f}','-i',video,'-frames:v','1',
                        '-vf',crop,p],capture_output=True)
def main():
    tag=sys.argv[1]; ids=[int(x) for x in sys.argv[2:]]
    d=os.path.join(WORK,tag); L={x['i']:x for x in json.load(open(os.path.join(d,'lines.json'),encoding='utf-8'))}
    tmp=os.path.join(d,'audit','_frames'); os.makedirs(tmp,exist_ok=True)
    video=CFG.video_for(tag); crop=CFG.crop_for(tag)
    jobs=[]
    for i in ids:
        ln=L[i]; t=(ln['start']+ln['end'])/2; jobs.append((i,t,os.path.join(tmp,f'skip_{i:04d}.png')))
    with ThreadPoolExecutor(8) as ex: list(ex.map(lambda j: grab(video,j[1],j[2],crop), jobs))
    cw,ch,per=1600,160,12
    for g in range(0,len(jobs),per):
        chunk=jobs[g:g+per]
        img=Image.new('RGB',(cw,len(chunk)*ch),'white'); dr=ImageDraw.Draw(img)
        for k,(i,t,p) in enumerate(chunk):
            yy=k*ch
            fp=Image.open(p) if os.path.isfile(p) else Image.new('RGB',(cw,ch-32),'black')
            img.paste(fp,(0,yy+20))
            dr.rectangle((0,yy,cw,yy+20),fill='black')
            o=L[i].get('yue_ocr',''); f=L[i].get('yue','')
            dr.text((4,yy+3),f"#{i} t={t:.1f} OCR[{o}] FUSE[{f}]",fill='yellow')
        suffix='' if g==0 else f'_{g//per+1}'
        op=os.path.join(d,f'skipcheck{suffix}.png'); img.save(op); print(op)
if __name__=='__main__': main()
