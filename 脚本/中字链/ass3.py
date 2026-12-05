# -*- coding: utf-8 -*-
"""ass3.py —— 版式三装配器：普通话中字源片 + 粤语音频，拼音/粤字贴顶、解释贴中字上方。

画面布局（与用户确认的方案C）：
    顶部   第一层 拼音（粤拼/广拼，Arial，贴画面上沿）
           第二层 粤语粤字（Microsoft YaHei）
    中部   （画面原样保留）
    底部   第三层 字词解释色卡（粤词 + 读音 ＝ 普通话释义），贴在原片烧录
           普通话字幕正上方——词义对照紧挨对应句子；实词暖黄、虚词蓝。
    最底   原片烧录的简体普通话字幕（不动）。

与 SOP1（tv_ass.py，粤字原位）和 SOP2（add_pinyin.py，双行贴顶）的差别：
  · 源片底部已有普通话字幕（= 免费的四层之「翻译」层），所以顶部不再出普通话行；
  · 解释色卡从顶部下沉到中文字幕上方，靠近它解释的普通话句子。

解释来源（优先级，可叠加）：
  1. --gloss gloss.json   LLM/人工解释（gloss_gen.py 批量生成，或手写；按句原文精确匹配）
  2. 内置 LEX3 词库自动补  上一步没盖到的句由词库两级补齐（实词即补/虚词降频）
同一词 12 句内不重复；每行最多 2 张卡。

用法：
  python ass3.py "字幕.srt"                        # 默认广拼+粤拼两版，PlayRes 720x576
  python ass3.py "字幕.srt" --w 1280 --h 720      # 其他分辨率
  python ass3.py "字幕.srt" --no-gloss            # 不出解释层
  python ass3.py "字幕.srt" --gloss gloss.json    # 人工解释优先
  python ass3.py "字幕.srt" --sub-band 0.815      # 原片中字带顶边（占高比例）
"""
import argparse
import json
import os
import re
import sys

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
from add_pinyin import parse_srt  # noqa: E402
from tv_ass import (AMBER, BG_COOL, BG_WARM, BLUE, GRAY, WHITE, ass_time,  # noqa: E402
                    py_of, rr, tw)

# --------------------------------------------------------------- 解释词库（长词在前）
# (粤语片段, 普通话释义, 是否虚词)；g=True 蓝卡（语法词），False 暖黄卡（实词）
LEX3 = [
    # —— 短语/俗语（最长优先，实词）——
    # EP08 沉淀（2026-12-05）
    ("唔使问阿贵", "不问也知道", False),
    ("尼姑上花轿", "歇后语：不可能的事", False),
    ("盲头乌蝇", "没头苍蝇，比喻瞎忙乱闯", False),
    ("独食难肥", "独吞没好处", False),
    ("落足嘴头", "说尽好话", False),
    ("唔三唔四", "不正经", False),
    ("鸡项仔", "未生蛋的母鸡，童子鸡", False),
    ("好意头", "图个吉利", False),
    ("收买佬", "收破烂的人", False),
    ("话事头", "做主的人", False),
    ("搞搞震", "捣乱瞎折腾", False),
    ("倾偈", "聊天", False),
    ("喇喇声", "赶紧", False),
    ("叻女", "聪明的姑娘", False),
    ("咸湿", "好色下流", False),
    ("糖水", "广东甜品甜汤", False),
    ("电大", "电视大学", False),
    ("费事", "懒得；麻烦", True),
    ("丑妇终须见家翁", "媳妇迟早要见公婆", False),
    ("大菌食细菌", "大欺小(俗语)", False),
    ("三姑六婆", "爱串门说是非的妇女", False),
    ("龙精虎猛", "精神健旺", False),
    ("花多眼乱", "选择多挑花眼", False),
    ("跛手跛脚", "手脚不便", False),
    ("穿柜桶底", "偷东家的钱", False),
    ("拉郎配", "硬凑对的婚配", False),
    ("唔好意思", "不好意思", True),
    ("唔单止", "不但", True),
    ("之但系", "但是", True),
    ("嗰阵时", "那时候", True),
    ("嗰阵", "那时候", True),
    ("嗰时", "那时候", True),
    ("细路仔", "小孩子", False),
    ("细路", "小孩", False),
    ("打工妹", "打工女孩", False),
    ("外省妹", "外省女孩", False),
    ("大阵仗", "大场面", False),
    ("大手笔", "出手阔绰", False),
    ("游车河", "开车兜风", False),
    ("摊大手板", "摊开手掌要钱", False),
    ("缩骨", "吝啬小气", False),
    ("烂赌", "好赌成性", False),
    ("捉棋", "下象棋", False),
    ("打尖", "插队", False),
    ("擦鞋", "讨好、拍马屁", False),
    # —— EP06 沉淀（2026-12-04，定稿新词回灌）——
    ("跌落地都攞翻揸沙", "摔倒了抓把沙(死不认错)", False),
    ("益人唔益你", "便宜别人不便宜自己", False),
    ("咁大只蛤乸随街跳", "天上不会掉馅饼", False),
    ("竹篙精", "高瘦如竹竿的人", False),
    ("化骨龙", "淘气败家的儿子", False),
    ("发烂渣", "耍无赖", False),
    ("马骝精", "机灵鬼(猴子精)", False),
    ("猪唛", "笨猪、傻蛋(骂人)", False),
    ("瘦蜢蜢", "瘦巴巴", False),
    ("瞌眼瞓", "打瞌睡", False),
    ("冚唪唥", "全部", False),
    ("好地地", "好端端的", False),
    ("话知佢", "管他呢", False),
    ("闩埋门", "关上门", False),
    ("静英英", "静悄悄", False),
    ("黐线", "疯了(骂人)", False),
    ("嘈交", "吵架", False),
    ("捉虫", "闹笑话、出洋相", False),
    ("抵死", "活该", False),
    ("知死", "知道完蛋", False),
    ("孤寒", "小气吝啬", False),
    ("蚀底", "吃亏", False),
    ("嬲", "生气", False),
    ("大拿拿", "大大方方、至少", False),
    ("北妹", "北方姑娘", False),
    ("著数", "好处、便宜", False),
    ("笋嘢", "划算的好东西", False),
    ("博懵", "趁乱占便宜", False),
    ("赖数", "赖账", False),
    ("掟煲", "分手(情侣)", False),
    ("蛤乸", "蛤蟆", False),
    ("叮当", "哆啦A梦(动画)", False),
    ("红波", "红球(抽奖)", False),
    ("一蚊", "一块钱", False),
    ("咪住", "等等、停住", True),
    ("天庥", "康天庥，康家长孙", False),
    ("阿宗", "康祈宗，康家二哥", False),
    ("阿光", "康祈光，康家大哥", False),
    ("阿婵", "苏妙婵，二嫂", False),
    ("香兰", "康祈光妻子，大嫂", False),
    # —— 外来媳妇本地郎（本片常驻人名/方言，自动兜底省人工注释）——
    ("康伯", "康家老太爷", False),
    ("康婶", "康家老太太", False),
    ("阿祖", "康祈祖，康家小儿子", False),
    ("幸子", "上海媳妇，讲上海话", False),
    ("祝师奶", "康家邻居祝太太", False),
    ("祝家姆妈", "上海话：祝家妈妈", False),
    ("十三点", "上海话：神经病、傻气", False),
    ("俺们", "北方口音：我们", False),
    ("雨遮", "雨伞", False),
    ("扭计骰", "魔方", False),
    ("劏鱼", "宰鱼剖鱼", False),
    ("生春", "产卵(鱼春=鱼卵)", False),
    ("执生", "随机应变、小心", False),
    ("阴公", "可怜(阴功)", False),
    ("大镬", "闯大祸", False),
    ("搞掂", "搞定", False),
    ("架撑", "工具、家什", False),
    ("罗柚", "屁股", False),
    ("伯爷公", "老大爷", False),
    ("老爷", "家翁(丈夫的父亲)", False),
    ("师奶", "家庭主妇、大婶", False),
    ("食嘢", "吃东西", False),
    ("食饭", "吃饭", False),
    ("饮茶", "上茶楼喝早茶", False),
    ("茶居", "茶楼", False),
    ("做大寿", "办寿宴", False),
    ("瞓觉", "睡觉", False),
    ("冲凉", "洗澡", False),
    ("起身", "起床", False),
    ("返工", "上班", False),
    ("放工", "下班", False),
    ("返学", "上学", False),
    ("讲嘢", "说话", False),
    ("倾偈", "聊天", False),
    ("睇下", "看看", False),
    ("搞唔掂", "搞不定", False),
    ("顶得顺", "受得了", False),
    ("眼金金", "瞪大眼睛", False),
    ("眼碌碌", "眼珠打转", False),
    ("大把水", "油水多", False),
    ("咩事", "什么事", True),
    ("乜事", "什么事", True),
    ("旧史", "过去的事", False),
    ("牛一", "生日(「生」字拆开)", False),
    ("而家", "现在", False),
    ("依家", "现在", False),
    ("点解", "为什么", True),
    ("点样", "怎么样", True),
    ("点算", "怎么办", True),
    ("乜嘢", "什么", True),
    ("咁样", "这样", True),
    ("噉样", "这样", True),
    ("边度", "哪里", True),
    ("边个", "谁", True),
    ("几时", "什么时候", True),
    ("几多", "多少", True),
    ("几耐", "多久", True),
    ("系咪", "是不是", True),
    ("唔系", "不是", True),
    ("定系", "还是", True),
    ("即系", "也就是说", True),
    ("净系", "只有", True),
    ("唔通", "难道", True),
    ("唔使", "不用", True),
    ("唔该", "麻烦你", True),
    ("唔好", "不要", True),
    ("唔知", "不知道", True),
    ("唔同", "不同", True),
    ("新抱", "儿媳妇", False),
    ("老豆", "爸爸", False),
    ("老爷", "公公(家翁)", False),
    ("奶奶", "婆婆(家姑)", False),
    ("阿嫲", "奶奶", False),
    ("家公", "公公", False),
    ("马騮", "猴子", False),
    ("荷包", "钱包", False),
    ("利是", "红包", False),
    ("老细", "老板", False),
    ("衰仔", "臭小子", False),
    ("仔女", "儿女", False),
    ("不嬲", "一向", True),
    ("跟住", "然后", True),
    ("但系", "但是", True),
    ("仲未", "还没", True),
    ("仲", "还", True),
    ("好耐", "很久", True),
    ("即刻", "马上", True),
    ("得闲", "有空", True),
    ("运吉", "讲大话骗人", True),
    ("沟女", "追女孩", False),
    ("走鬼", "快跑!(小贩避查)", True),
    ("多谢", "谢谢", False),
    ("屋企", "家", False),
    ("出面", "外面", False),
    ("入面", "里面", False),
    ("一齐", "一起", False),
    ("听日", "明天", False),
    ("寻日", "昨天", False),
    ("琴日", "昨天", False),
    ("落雨", "下雨", False),
    ("落车", "下车", False),
    ("银包", "钱包", False),
    ("后生", "年轻", False),
    ("犀利", "厉害", False),
    ("蚀底", "吃亏", False),
    ("帮衬", "光顾", False),
    ("夹份", "凑份子", False),
    ("揼骨", "按摩", False),
    ("醒目", "机灵", False),
    ("得意", "可爱", False),
    # —— EP01 校对中沉淀的常用词（2026-12-03 v3）——
    ("梗系", "当然", True), ("大佬", "大哥", False), ("中意", "喜欢", False),
    ("铺头", "店铺", False), ("求其", "随便", False), ("坐低", "坐下", False),
    ("白车", "救护车", False), ("摆酒", "办酒席", False), ("靓女", "美女", False),
    ("收声", "闭嘴", True), ("攞命", "要命", False), ("跌咗", "掉了", False),
    ("话唔定", "说不定", True), ("话咁易", "轻而易举", False), ("头先", "刚才", True),
    ("只系", "只是", True), ("细个", "年纪小", False), ("生仔", "生孩子", False),
    ("拎", "拿", False), ("耐", "久", True), ("廿", "二十", False),
    ("癫", "疯", False), ("啩", "吧(揣测)", True), ("添", "还/更(语气)", True),
    ("正", "棒", False), ("乜", "什么", True),
    ("睇", "看", False),
    ("搵", "找", False),
    ("攞", "拿", False),
    ("俾", "给", False),
    ("谂", "想", False),
    ("锡", "疼", False),
    ("叻", "能干", False),
    ("衰", "坏", False),
    ("嬲", "生气", False),
    ("恶", "凶", False),
    ("攰", "累", False),
    ("弊", "糟糕", False),
    ("喊", "哭", False),
    ("执", "捡", False),
    ("捱", "苦熬", False),
    ("嗌", "叫/喊", False),
    ("咪", "别", True),
    ("佢哋", "他们", True),
    ("嗰个", "那个", False),
    ("呢个", "这个", False),
    ("嗰啲", "那些", False),
    ("呢啲", "这些", False),
    ("嚟", "来", True),
    ("咗", "了", True),
    ("嘅", "的", True),
    ("哋", "们", True),
    ("冇", "没", True),
    ("啲", "些", True),
    ("咁", "这么", True),
    ("噉", "那样", True),
    ("喺", "在", True),
    ("㗎", "的", True),
    ("喎", "哦", True),
    ("啫", "而已", True),
    ("咯", "了", True),
    ("啰", "了", True),
    ("嘞", "了", True),
    ("蚊", "块钱", False),
    ("惊", "怕", True),
    ("佢", "他/她", True),
    # 2026-12-04 EP09 沉淀
    ("康科", "康科长(同事称呼)", False),
    ("私己钱", "私房钱", False),
    ("懵成成", "傻乎乎", False),
    ("密斟", "密谈", False),
    ("冇拖冇欠", "互不相欠", False),
    ("大花洒", "花钱大手大脚", False),
    ("砸晒仓", "全部买入", False),
    ("托手㬹", "拒绝、不给面子", False),
    ("四万咁口", "笑得合不拢嘴", False),
    ("炒窿", "亏钱(炒股)", False),
    ("落班", "下班", False),
]

HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ZH,Microsoft YaHei,{zh_fs},&H00FFFFFF,&H000000FF,&H00000000,&H7F000000,0,0,0,0,100,100,0.6,0,1,2.6,1.2,8,30,30,0,1
Style: PY,Arial,{py_fs},&H00FFFFFF,&H000000FF,&H00000000,&H7F000000,0,0,0,0,100,100,0,0,1,2.2,1,8,30,30,0,1
Style: NOTE,Microsoft YaHei,{c_fs},&H00ECEAE3,&H000000FF,&H00000000,&H7F000000,0,0,0,0,100,100,0.3,0,1,2.0,0.8,8,30,30,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

CJK = re.compile(r"[\u3400-\u9fff]")


def clean_text(t):
    """半角问号是「不确定标记」不是画面字符（工作区铁律），一律删除。"""
    t = t.replace("\ufeff", " ").replace("?", "")
    return re.sub(r"\s+", " ", t).strip()


def t2s(t):
    h, m, rest = t.strip().split(":")
    s, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def load_cues(path):
    cues = []
    for _, times, lines in parse_srt(open(path, encoding="utf-8-sig").read()):
        text = clean_text(" ".join(lines))
        if not text or not CJK.search(text):
            continue
        a, b = [x.strip() for x in times.split("-->")]
        cues.append({"start": t2s(a), "end": t2s(b), "text": text, "gloss": []})
    for i, c in enumerate(cues):        # 修重叠
        if i and c["start"] < cues[i - 1]["end"]:
            c["start"] = cues[i - 1]["end"] + 0.02
        if c["end"] <= c["start"]:
            c["end"] = c["start"] + 0.8
    return cues


def apply_manual(cues, path):
    data = json.load(open(path, encoding="utf-8"))
    by_text = {clean_text(x.get("text", "")): x.get("gloss") or [] for x in data}
    n = 0
    for c in cues:
        g = by_text.get(c["text"])
        if g:
            c["gloss"] = [x for x in g if x.get("yue")][:3]
            n += 1
    return n


def auto_gloss(cues, gap=12, every=3, max_per=2):
    """两级补词：实词(内容词)句中出现即补；虚词降频（每 every 句一处，
    上一句已有色卡或本行已有卡时跳过）；同一词 gap 句内不重复；
    每行最多 max_per 张卡（第二张仅限实词，避免视觉堆叠）。"""
    last_at, prev_chip, n = {}, False, 0
    for i, c in enumerate(cues):
        if c["gloss"]:
            prev_chip = True
            continue
        added = 0
        for yue, zh, g in LEX3:
            if added >= max_per:
                break
            if yue not in c["text"]:
                continue
            if any(x.get("yue") == yue for x in c["gloss"]):
                continue
            if i - last_at.get(yue, -10 ** 6) < gap:
                continue
            if g and (i % every or prev_chip or added):
                continue
            c["gloss"].append({"yue": yue, "zh": zh, "g": g})
            last_at[yue] = i
            added += 1
        prev_chip = bool(c["gloss"])
        n += bool(c["gloss"])
    return n


def build(cues, scheme, W, H, sub_band, out_path):
    s = H / 720.0
    zh_fs, py_fs = int(40 * s), int(24 * s)
    c_fs, c_rd, c_zh = int(24 * s), int(15 * s), int(20 * s)
    py_y = max(2, int(10 * s))
    zh_y = py_y + int(py_fs * 1.5)
    chips_y = int(H * sub_band) - int(56 * s)
    maxw = int(W * 0.92)
    cx = W // 2
    head = HEAD.format(w=W, h=H, zh_fs=zh_fs, py_fs=py_fs, c_fs=c_fs)
    ev = []

    for c in cues:
        st, et = ass_time(c["start"]), ass_time(c["end"])
        zh = c["text"]
        rom = py_of(zh, scheme)
        if not rom:
            continue
        # 第一层：拼音（贴画面上沿）
        fs = py_fs
        if tw(rom, fs) > maxw:
            fs = max(int(py_fs * 0.68), int(fs * maxw / tw(rom, fs)))
        ev.append("Dialogue: 0,%s,%s,PY,,0,0,0,,{\\an8\\pos(%d,%d)\\fs%d}%s"
                  % (st, et, cx, py_y, fs, rom))
        # 第二层：粤字
        fs = zh_fs
        if tw(zh, fs) > maxw:
            fs = max(int(zh_fs * 0.7), int(fs * maxw / tw(zh, fs)))
        ev.append("Dialogue: 0,%s,%s,ZH,,0,0,0,,{\\an8\\pos(%d,%d)\\fs%d}%s"
                  % (st, et, cx, zh_y, fs, zh))
        # 第三层：解释色卡（贴原片中字上方）
        chips = [g for g in c["gloss"] if g.get("yue")][:3]
        if not chips:
            continue
        parts = []
        for g in chips:
            w1 = tw(g["yue"], c_fs)
            wr = tw(" " + py_of(g["yue"], scheme), c_rd)
            wz = tw("＝" + g.get("zh", ""), c_zh)
            parts.append((g, w1, wr, wz, w1 + 9 * s + wr + 9 * s + wz))
        gap, pad = 16 * s, 18 * s
        total = sum(p[4] + pad * 2 for p in parts) + gap * (len(parts) - 1)
        x = cx - total / 2
        for g, w1, wr, wz, twd in parts:
            bw = twd + pad * 2
            bg = BG_COOL if g.get("g") else BG_WARM
            ev.append("Dialogue: 1,%s,%s,NOTE,,0,0,0,,"
                      "{\\an7\\pos(%.1f,%.1f)\\p1\\bord0\\shad0\\1c%s\\1a&H28&}"
                      % (st, et, x, chips_y - 9 * s, bg)
                      + rr(0, 0, bw, 44 * s, 22 * s) + "{\\p0}")
            color = BLUE if g.get("g") else AMBER
            xt = x + pad
            ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,{\\an7\\pos(%.1f,%d)\\fs%d\\c%s}%s"
                      % (st, et, xt, chips_y, c_fs, color, g["yue"]))
            xt += w1 + 9 * s
            ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,"
                      "{\\an7\\pos(%.1f,%d)\\fnArial\\fs%d\\c%s}%s"
                      % (st, et, xt, chips_y + 4 * s, c_rd, GRAY,
                         py_of(g["yue"], scheme)))
            xt += wr + 9 * s
            ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,{\\an7\\pos(%.1f,%d)\\fs%d\\c%s}＝%s"
                      % (st, et, xt, chips_y, c_zh, WHITE, g.get("zh", "")))
            x += bw + gap

    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + "\n".join(ev) + "\n")
    return len(ev)


def main():
    ap = argparse.ArgumentParser(description="版式三：拼音/粤字贴顶 + 解释贴中字上方")
    ap.add_argument("srt")
    ap.add_argument("--w", type=int, default=720)
    ap.add_argument("--h", type=int, default=576)
    ap.add_argument("--scheme", choices=["both", "gwping", "jyutping"], default="both")
    ap.add_argument("--sub-band", type=float, default=0.815,
                    help="原片烧录中字带顶边（占画面高度比例，色卡贴其上方）")
    ap.add_argument("--gloss", default=None, help="人工解释 gloss.json（按句原文精确匹配）")
    ap.add_argument("--no-gloss", action="store_true", help="不出解释层")
    ap.add_argument("-o", "--outdir", default=None)
    args = ap.parse_args()

    cues = load_cues(args.srt)
    n_manual = 0
    if args.gloss:
        n_manual = apply_manual(cues, args.gloss)
    n_auto = 0 if args.no_gloss else auto_gloss(cues)
    n_note = sum(1 for c in cues if c["gloss"])

    schemes = ["gwping", "jyutping"] if args.scheme == "both" else [args.scheme]
    label = {"gwping": "广拼版", "jyutping": "粤拼版"}
    outdir = args.outdir or os.path.dirname(os.path.abspath(args.srt))
    base = os.path.splitext(os.path.basename(args.srt))[0]
    for sc in schemes:
        out = os.path.join(outdir, f"{base}_{label[sc]}.ass")
        n = build(cues, sc, args.w, args.h, args.sub_band, out)
        print(f"[完成] {label[sc]}: {len(cues)} 条 / {n} 个事件 -> {os.path.basename(out)}")
    print(f"[解释] 人工 {n_manual} / 自动 {n_auto}，共 {n_note}/{len(cues)} 句带解释")
    return 0


if __name__ == "__main__":
    sys.exit(main())
