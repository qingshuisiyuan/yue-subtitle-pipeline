# -*- coding: utf-8 -*-
"""通用 skip 抽帧拼图：python probe_skip_frames.py <tag> <t1,t2,t3,...>"""
import cv2, os, sys
from PIL import Image, ImageDraw
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, '_work', 'tv'))
import src_config as CFG
tag = sys.argv[1]
ts = [float(x) for x in sys.argv[2].split(',')]
V = CFG.video_for(tag)
cap = cv2.VideoCapture(V)
ims = []
for t in ts:
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, frame = cap.read()
    if not ok:
        print('读取失败', t); continue
    im = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).resize((640, 360))
    ImageDraw.Draw(im).text((6, 6), f'{t:.1f}s', fill='yellow', stroke_width=1, stroke_fill='black')
    ims.append(im)
cap.release()
cols = 2
rows = (len(ims) + cols - 1) // cols
canvas = Image.new('RGB', (640 * cols, 360 * rows), 'black')
for k, im in enumerate(ims):
    canvas.paste(im, ((k % cols) * 640, (k // cols) * 360))
out = os.path.join(ROOT, '港剧工作区', tag, 'skip_probe.png')
canvas.save(out)
print('saved', out, len(ims))
