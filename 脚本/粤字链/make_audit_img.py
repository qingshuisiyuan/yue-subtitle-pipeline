# -*- coding: utf-8 -*-
"""生成「画面硬字幕 vs 定稿」对照拼图，供视觉逐行核对。
用法: make_audit_img.py 悠02 419 431 516 ...   (行号列表)
输出: 港剧工作区/<tag>/audit/audit_<start>.png
"""
import json, os, sys, subprocess
from PIL import Image, ImageDraw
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

WORK=os.path.join(ROOT,"港剧工作区")
import src_config as CFG   # 片源路径统一从 脚本/公共/src_config.py 取

def main():
    tag=sys.argv[1]; ids=[int(x) for x in sys.argv[2:]]
    d=os.path.join(WORK,tag)
    L={x['i']:x for x in json.load(open(os.path.join(d,'lines.json'),encoding='utf-8'))}
    F={x['i']:x for x in json.load(open(os.path.join(d,'final.json'),encoding='utf-8'))}
    out=os.path.join(d,'audit'); os.makedirs(out,exist_ok=True)
    video=CFG.video_for(tag)
    tmp=os.path.join(out,'_frames'); os.makedirs(tmp,exist_ok=True)
    # 每行一格：上方放大画面字幕带，下方定稿 yue + zh + 画面OCR
    cw,ch=1400,150
    cells=[]
    for i in ids:
        ln=L[i]; f=F[i]
        t=(ln['start']+ln['end'])/2
        p=os.path.join(tmp,f'{i:04d}.png')
        if not os.path.isfile(p):
            subprocess.run(['ffmpeg','-v','error','-y','-ss',f'{t:.2f}','-i',video,
                            '-frames:v','1','-vf','crop=1240:100:20:605,scale=1400:105:flags=lanczos',p],
                           capture_output=True)
        if not os.path.isfile(p): continue
        cells.append((i,p,ln.get('yue_ocr',''),f.get('yue',''),f.get('zh','')))
    per=12
    for g in range(0,len(cells),per):
        chunk=cells[g:g+per]
        img=Image.new('RGB',(cw,len(chunk)*ch),'white'); dr=ImageDraw.Draw(img)
        for k,(i,p,o,y,z) in enumerate(chunk):
            yy=k*ch
            img.paste(Image.open(p),(0,yy))
            dr.rectangle((0,yy,cw,yy+18),fill='black')
            dr.text((4,yy+2),f"#{i} 画面OCR[{o}]  定稿[{y}]  译[{z}]",fill='yellow')
        op=os.path.join(out,f'audit_{ids[g]:04d}.png')
        img.save(op); print(op, img.size)

if __name__=='__main__': main()
