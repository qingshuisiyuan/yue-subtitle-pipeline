# -*- coding: utf-8 -*-
"""逐行核对 final.yue 与画面 OCR：用词级读音相似度挑出真错配。
OCR 的粤语虚词会错（喺→咽），但实词/字数可靠；把虚词剔除后比对，
若定稿读音与画面读音差异大，说明串句/错字（如 醉→罪、入去啦→只朋友）。
"""
import json, os, sys, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from tv_ass import py_tokens
from tv_fuse import simp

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

WORK = os.path.join(ROOT, "港剧工作区")
# 粤语虚词/ OCR 常见错字：这些字 OCR 不可靠，比对时剔除
SKIP = set("嘅咗哋喺佢嗰咩嚟啲咁唔冇噉乜嘢搵㗎噃喎囉囖嘞唔咽既咕条嗪既嗻系係")
def toks(s):
    out=[]
    for t in py_tokens(simp(s), "jyutping"):
        base=re.sub(r"\d+$","",t)
        ch = base
        out.append((t,ch))
    return out
def content_chars(s):
    return [c for c in simp(s) if c not in SKIP and c not in "，。！？、,.!? "]

def main():
    for tag in sys.argv[1:]:
        d=os.path.join(WORK,tag)
        L=json.load(open(os.path.join(d,"lines.json"),encoding="utf-8"))
        F={x["i"]:x for x in json.load(open(os.path.join(d,"final.json"),encoding="utf-8"))}
        rows=[]
        for ln in L:
            f=F.get(ln["i"],{}); y=f.get("yue",""); o=ln.get("yue_ocr","")
            if not y or not o: continue
            # 内容字（去虚词）读音比对
            oc=content_chars(o); yc=content_chars(y)
            if len(oc)<2 or len(yc)<2: continue
            osp=py_tokens("".join(oc),"jyutping"); ysp=py_tokens("".join(yc),"jyutping")
            # 共同读音数
            common=len(set(osp)&set(ysp))
            ratio=common/max(1,min(len(set(osp)),len(set(ysp))))
            # 字数差（画面字数 vs 定稿字数，去虚词后）
            ldiff=abs(len(oc)-len(yc))/max(1,len(oc))
            if ratio<0.5 or ldiff>0.6:
                rows.append((ln["i"],round(ratio,2),round(ldiff,2),
                             o[:28],y[:28],f.get("zh","")[:22]))
        out=os.path.join(d,"读音核对.md")
        with open(out,"w",encoding="utf-8") as fh:
            fh.write(f"# {tag} 读音核对（final.yue vs 画面 OCR）\n\n共 {len(rows)} 条可疑\n\n")
            fh.write("| # | 读音重合 | 字数差 | 画面OCR | 定稿yue | 普通话 |\n|---|---|---|---|---|---|\n")
            for r in rows:
                fh.write("| %d | %.2f | %.2f | %s | %s | %s |\n"%r)
        print(f"[{tag}] {len(rows)} 条可疑 -> {out}")
        for r in rows[:30]: print("  ",r)

if __name__=="__main__": main()
