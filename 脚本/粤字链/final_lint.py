# -*- coding: utf-8 -*-
"""交付前文字质量闸门（P0）。用法: python final_lint.py <tag>
检查：半角 ? 泄漏、禁用字、key.at 失效、gloss 超限、重复句注释不一致、字数≠画面真值。
输出 <tag>/lint报告.md；有 ERROR 时 exit 1。只读，不改任何数据。
"""
import json, os, re, sys, collections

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

sys.path.insert(0, ROOT)
WORK = os.path.join(ROOT, '港剧工作区')
FORBIDDEN = '係揾㖞㩒'
PUNCT = '，。！？、,.!?…；："「」『』()（） \n\u3000-－'

def norm(s):
    return ''.join(c for c in (s or '') if c not in PUNCT)

def main():
    if len(sys.argv) < 2: sys.exit('用法: python final_lint.py <tag>')
    tag = sys.argv[1]
    d = os.path.join(WORK, tag)
    F = json.load(open(os.path.join(d, 'final.json'), encoding='utf-8'))
    truth = {}
    tp = os.path.join(d, '画面真值.md')
    if os.path.isfile(tp):
        for ln in open(tp, encoding='utf-8'):
            m = re.match(r'#(\d+)\|(.*)', ln.strip())
            if m: truth[int(m.group(1))] = m.group(2).strip()
    errs = collections.defaultdict(list)
    warns = collections.defaultdict(list)
    for x in F:
        i, y, z = x['i'], x.get('yue', ''), x.get('zh', '')
        if '?' in y:
            errs['半角?泄漏'].append((i, y))
        if '?' in y and '？' in y:
            errs['问号宽窄混用'].append((i, y))
        bad = [c for c in y if c in FORBIDDEN]
        if bad: errs['禁用字'].append((i, ''.join(bad)))
        k = x.get('key')
        for kk in (k if isinstance(k, list) else [k] if k else []):
            at = kk.get('at', '')
            if at and at not in z: errs['key.at不在zh'].append((i, at, z))
        g = x.get('gloss') or []
        if len(g) > 3: errs['gloss超3'].append((i, len(g)))
        if truth and i in truth and truth[i] and y:
            if len(norm(y)) != len(norm(truth[i])):
                errs['字数≠画面真值'].append((i, truth[i], y))
        if bool(y) != bool(z): warns['yue/zh空值不一致'].append((i, y, z))
    byzh = collections.defaultdict(list)
    for x in F:
        if x.get('zh'): byzh[x['zh']].append(x)
    for z, xs in byzh.items():
        if len(xs) > 1:
            sigs = {json.dumps(x.get('key') or x.get('gloss'), ensure_ascii=False, sort_keys=True) for x in xs}
            if len(sigs) > 1: warns['重复译文注释不一致'].append((z, [x['i'] for x in xs]))
    lines = [f'# {tag} 文字质量闸门报告', '', f'定稿 {len(F)} 行；ERROR {sum(map(len,errs.values()))}；WARN {sum(map(len,warns.values()))}', '']
    for title, dct in (('## ERROR（必须修）', errs), ('## WARN（人工确认）', warns)):
        lines += [title, '']
        for k, v in dct.items():
            lines += [f'### {k}（{len(v)}）', '']
            for row in v[:60]: lines.append('- ' + ' | '.join(map(str, row)))
            if len(v) > 60: lines.append(f'- …另有 {len(v)-60} 条')
            lines.append('')
    out = os.path.join(d, 'lint报告.md')
    open(out, 'w', encoding='utf-8').write('\n'.join(lines))
    print(f'[final_lint] {tag}: ERROR {sum(map(len,errs.values()))} / WARN {sum(map(len,warns.values()))} -> {out}')
    for k, v in errs.items(): print(f'  [ERROR] {k}: {len(v)}')
    sys.exit(1 if errs else 0)

if __name__ == '__main__': main()