# -*- coding: utf-8 -*-
"""用修复后的 compose（ASR 繁→简）重算现有 lines 的 yue，保持行号不变。

背景：tv_fuse.py 的 compose 曾把繁体 ASR 与简体 OCR 直接比对，吞掉画面上的字。
此脚本按每条 line 的 cue 索引回查 cues/asr，重算 yue，不增删行。
"""
import json, os, sys
from tv_fuse import compose, strip_punct, simp, overlap, split_text, MAX_SEG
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

WORK=os.path.join(ROOT,'港剧工作区')

def main():
    tag=sys.argv[1]
    d=os.path.join(WORK,tag)
    cues=json.load(open(os.path.join(d,'cues.json'),encoding='utf-8'))
    asr=json.load(open(os.path.join(d,'asr.json'),encoding='utf-8'))
    lines=json.load(open(os.path.join(d,'lines.json'),encoding='utf-8'))
    # 重建 pieces（与 tv_fuse 相同）
    pieces={i:[] for i in range(len(cues))}
    for s in asr:
        text=s['text'].strip()
        if s['dur']>MAX_SEG or not strip_punct(text): continue
        ov=[(i,overlap(cues[i]['start'],cues[i]['end'],s['start'],s['end'])) for i in range(len(cues))]
        ov=[(i,o) for i,o in ov if o>=0.12]
        if not ov: continue
        ov.sort(key=lambda x:cues[x[0]]['start'])
        parts=split_text(text,[o for _,o in ov])
        for (i,_o),p in zip(ov,parts):
            if strip_punct(p): pieces[i].append((s['start'],strip_punct(p)))
    changed=[]
    for ln in lines:
        ci=ln.get('cue')
        if ci is None or ci>=len(cues): continue
        ocr=strip_punct(simp(cues[ci]['text']))
        asr_txt=strip_punct(''.join(p for _t,p in sorted(pieces[ci])))
        if not ocr or not asr_txt: continue
        yue,fixed,dropped=compose(ocr,asr_txt)
        for a,b in {'係':'系','\U00020BB6':'嗰'}.items(): yue=yue.replace(a,b)
        yue=simp(yue)
        if yue!=ln['yue']:
            changed.append((ln['i'],ln['yue'],yue))
            ln['yue']=yue
    json.dump(lines,open(os.path.join(d,'lines.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    print(f'[{tag}] 重算 {len(changed)} 行')
    for c in changed[:10]: print(f'   #{c[0]} {c[1][:24]} -> {c[2][:24]}')
    return 0

if __name__=='__main__': sys.exit(main())
