# -*- coding: utf-8 -*-
"""生成判稿输入：行号|画面真值(繁)|骨架|FUSE|ASR/WIN 旁证。
判稿 agent 只读本文件 + 疑点清单写 fix*.py，零图片上下文。
"""
import json, os, re, sys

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

WORK = os.path.join(ROOT, "港剧工作区")
tag = sys.argv[1]
d = os.path.join(WORK, tag)

def load(n):
    p = os.path.join(d, n)
    return json.load(open(p, encoding='utf-8')) if os.path.isfile(p) else []

truth = {}
for ln in open(os.path.join(d, '画面真值.md'), encoding='utf-8'):
    m = re.match(r'#(\d+)\|(.*)', ln.strip())
    if m:
        truth[int(m.group(1))] = m.group(2).strip()

L = {x['i']: x for x in load('lines.json')}
wins = load('asr_win.json')

def cut(x, n=60):
    x = x or ''
    return x if len(x) <= n else x[:n-1] + '…'

out = []
for i in sorted(truth):
    ln = L.get(i)
    if not ln:
        continue
    sk = cut(ln.get('yue_ocr', ''))
    fu = cut(ln.get('yue', ''))
    # 旁证：FUSE 或 asr_win
    sec = ln.get('yue', '') if ln.get('src') == 'ocr+asr' else ''
    if not sec:
        m = (ln['start'] + ln['end']) / 2
        best, bo = '', 0
        for w in wins:
            ov = min(ln['end'], w['end']) - max(ln['start'], w['start'])
            if ov > bo:
                bo, best = ov, w.get('text', '')
        sec = best if bo > 0 else ''
    out.append(f"{i}|{truth[i]}|{sk}|{fu}|{cut(sec)}")

p = os.path.join(d, 'judge_input.txt')
open(p, 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print(f'{len(out)} 行 -> {p}')
