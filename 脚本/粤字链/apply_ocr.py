# -*- coding: utf-8 -*-
"""【新流程】以画面 OCR 骨架重建 final.json 的 yue（画面=真值）。

与旧流程区别：
  旧：tv_fuse 用 ASR 切字 → ASR 会吞掉画面上的字（画面11字→定稿8字），拼音跟着缺
  新：ocr2yue 从画面 OCR 生成骨架（字数=画面），只做确定性错字映射，不删字

用法:
  python apply_ocr.py 悠02 --dry      # 只报告会改哪些行
  python apply_ocr.py 悠02            # 写 final.json（自动备份）
  python apply_ocr.py 悠02 --keep 1,110,431   # 保留这些行的人工定稿（已目视确认）
"""
import argparse, json, os, shutil, sys, datetime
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
sys.path.insert(0,ROOT)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('tag'); ap.add_argument('--dry',action='store_true')
    ap.add_argument('--keep',default='',help='逗号分隔的行号，保留人工定稿')
    args=ap.parse_args()
    d=os.path.join(WORK,args.tag)
    F=json.load(open(os.path.join(d,'final.json'),encoding='utf-8'))
    O={x['i']:x for x in json.load(open(os.path.join(d,'ocr_lines.json'),encoding='utf-8'))}
    keep=set(int(x) for x in args.keep.split(',') if x.strip())
    changed=[]; skipped=[]
    for f in F:
        i=f['i']
        if i in keep: continue
        o=O.get(i,{}).get('yue','')
        if not o: continue
        old=f.get('yue','')
        # 骨架与旧稿字数相同但字形不同：可能是同一句的OCR变体，也采用骨架（更贴画面）
        if o!=old:
            changed.append((i,old,o)); f['yue']=o
        else: skipped.append(i)
    print(f'[apply_ocr] 改 {len(changed)} 行 / 保持 {len(skipped)} 行 / 保留人工 {len(keep)} 行')
    for c in changed[:15]: print(f'   #{c[0]} {c[1][:22]} -> {c[2][:22]}')
    if args.dry: return 0
    # 备份
    ts=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    bk=os.path.join(ROOT,'备份',ts); os.makedirs(bk,exist_ok=True)
    shutil.copyfile(os.path.join(d,'final.json'),os.path.join(bk,f'{args.tag}_final.json'))
    json.dump(F,open(os.path.join(d,'final.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    print(f'   备份 {bk}')
    return 0

if __name__=='__main__': sys.exit(main())
