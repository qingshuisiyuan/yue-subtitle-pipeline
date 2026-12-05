# -*- coding: utf-8 -*-
"""【新流程核心】以画面 OCR 为骨架生成粤语文本。

铁律：画面硬字幕是文本真值（99.9% 正确）。OCR 认出的字 = 画面上真实存在的字，
字数绝不能删。ASR 曾被用来覆盖 OCR，导致串句/漏字（画面 11 字定稿 8 字），
本脚本改为：OCR 为骨架 + 确定性错字映射；拼音由本脚本文本生成，保证字数对齐画面。

用法:
  python ocr2yue.py 悠02                 # 生成 ocr_lines.json + ocr_draft.md
  python ocr2yue.py --map                # 打印字级映射表
输出: 港剧工作区/<tag>/ocr_lines.json  [{i,start,end,yue,yue_ocr,cue}]
"""
import argparse, json, os, sys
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
from tv_fuse import simp

WORK = os.path.join(ROOT, "港剧工作区")

# 字级：OCR 常见误认 → 正确粤语字（来自 SOP + 三集 2547 行人工目视验证）
CH = {
    # 唔
    '晤':'唔','暗':'唔','语':'唔','陪':'唔',
    # 佢
    '傈':'佢','佰':'佢','恒':'佢','伯':'佢','但':'佢',
    # 咁
    '泔':'咁','哺':'咁','附':'咁','喵':'咁','叫':'咁',
    # 嚟
    '嗪':'嚟','黎':'嚟','唛':'嚟','噻':'嚟','喙':'嚟',
    # 嘅
    '既':'嘅','慨':'嘅','概':'嘅','厩':'嘅','咏':'嘅',
    # 咗
    '咕':'咗','佐':'咗',
    # 系 / 喺（按词级优先，见 WORD）
    '孫':'系','孙':'系','係':'系','条':'系','條':'系',
    # 嗰
    '個':'嗰','咖':'嗰',
    # 冇
    '右':'冇',
    # 啲
    '哟':'啲','帕':'啲','的':'啲','呐':'啲',
    # 哋
    '驰':'哋','咄':'哋','吡':'哋',
    # 语气/句末
    '呀':'啊','喝':'喎','涡':'㖞','蜗':'㖞','嗝':'㖞','唱':'㖞',
    # 实词
    '野':'嘢','嘟':'嘢','嚼':'嘢','烃':'烟','嗓':'错','藕':'黐','综':'线',
    '返':'翻','理':'埋','搅':'搞','泉':'全','提':'揾','摄':'揾',
    '豹':'够','钟':'中','尺':'只','售':'只','双':'只',
    '沸':'冲','喘':'啱','略':'咯','叶':'弃','谅':'谂','论':'谂',
    '呋':'咗','狗':'够','行':'冇','丽':'晒','师':'吓','嗽':'嚟','鸭':'喎','间':'问',
    '•':'，','嗓':'嚟','藕':'黐','综':'线',
}
# 词级（长词优先替换，处理字级会误判的多音）
WORD = {
    '叫样喇':'咁樣喇','喵样':'咁樣','附样':'咁樣','哺又':'咁又',
    '咽嗰':'嗰','的啲':'啲',
    '我真条':'我真系','你真条':'你真系','条度':'喺度','度':'度',
    '她条':'佢喺','我条':'我喺','你条':'你喺',
    '有右':'有冇',
    '呢啦嘟':'呢啲嘢','呢啲嘟':'呢啲嘢',
    '人行醉':'人冇醉','我行醉':'我冇醉',
    '豹晒磁性':'夠曬磁性','张纸':'張紙','将支':'將紙',
    '人驰':'人哋','驰喇':'哋啦',
    '所请涡':'所謂喎','所调过':'所謂喎',
    '吡摸台脚':'，摸台脚',
    '对晤住':'对唔住',
    ' pinch':'',
}

def conv(ocr):
    s = simp(ocr or '')
    for k in sorted(WORD, key=len, reverse=True):
        if k and k in s:
            s = s.replace(k, WORD[k])
    return ''.join(CH.get(c, c) for c in s)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('tag', nargs='?')
    ap.add_argument('--map', action='store_true')
    args = ap.parse_args()
    if args.map:
        print('字级映射:', ' '.join(f'{k}->{v}' for k, v in CH.items()))
        return 0
    d = os.path.join(WORK, args.tag)
    lines = json.load(open(os.path.join(d, 'lines.json'), encoding='utf-8'))
    out = []
    for ln in lines:
        o = ln.get('yue_ocr', '')
        y = conv(o) if o else ''
        out.append({'i': ln['i'], 'start': ln['start'], 'end': ln['end'],
                    'cue': ln.get('cue'), 'yue': y, 'yue_ocr': o})
    p = os.path.join(d, 'ocr_lines.json')
    json.dump(out, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    md = os.path.join(d, 'ocr_draft.md')
    with open(md, 'w', encoding='utf-8') as f:
        f.write(f'# {args.tag} OCR 骨架稿（画面真值，待人工翻译 zh）\n\n'
                f'共 {len(out)} 条。yue 来自画面 OCR + 确定性错字映射，字数=画面字数。\n\n')
        f.write('| # | 起 | yue(OCR骨架) | 原OCR |\n|---|---|---|---|\n')
        for x in out:
            f.write(f"| {x['i']} | {x['start']:.2f} | {x['yue']} | {x['yue_ocr']} |\n")
    print(f'[OCR骨架] {len(out)} 条 -> {p} / {md}')
    return 0

if __name__ == '__main__':
    sys.exit(main())
