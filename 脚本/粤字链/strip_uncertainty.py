# -*- coding: utf-8 -*-
"""清理 final.json 中抄字遗漏的半角 ?（P0 补救工具，不重出 ASS/MP4）。
用法: python strip_uncertainty.py <tag> [--apply]
默认只预览；--apply 时先备份再写回 final.json。画面真有问号用全角 ？，不受影响。
"""
import json, os, sys, shutil, datetime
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

F = os.path.join(ROOT, '港剧工作区', sys.argv[1], 'final.json')
data = json.load(open(F, encoding='utf-8'))
hits = [(x['i'], x['yue']) for x in data if '?' in x.get('yue','')]
print(f'半角? 行 {len(hits)}:', [i for i,_ in hits][:60])
if '--apply' in sys.argv and hits:
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    bdir = os.path.join(ROOT, '备份', ts + '_stripq')
    os.makedirs(bdir, exist_ok=True)
    shutil.copy2(F, os.path.join(bdir, os.path.basename(F)))
    for x in data:
        if '?' in x.get('yue',''): x['yue'] = x['yue'].replace('?', '')
    json.dump(data, open(F,'w',encoding='utf-8'), ensure_ascii=False, indent=1)
    print('已写回', F, '备份', bdir, '—— 如需同步成片请重跑 tv_ass + tv_build')
