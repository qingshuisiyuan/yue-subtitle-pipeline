# -*- coding: utf-8 -*-
"""
粤语字幕注音：每个字/标点一个音节 token，拼音行在上、汉字行在下。

输出两种格式、两种拼音方案：
  *_广拼版.srt / .ass   广州话拼音方案（省拼）
  *_粤拼版.srt / .ass   香港语言学学会粤拼 Jyutping

用法：
  python add_pinyin.py 字幕.srt              # 默认只出「广拼版」
  python add_pinyin.py 字幕.srt --scheme both   # 需要时再出粤拼
  python add_pinyin.py *.srt
"""
import argparse
import os
import re
import sys

import ToJyutping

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


# ---------------------------------------------------------------- 粤拼 -> 广拼
FINAL_MAP = {
    "aa": "a", "aai": "ai", "aau": "ao", "aam": "am", "aan": "an",
    "aang": "ang", "aap": "ab", "aat": "ad", "aak": "ag",
    "a": "e", "ai": "ei", "au": "eo", "am": "em", "an": "en",
    "ang": "eng", "ap": "eb", "at": "ed", "ak": "eg",
    "e": "\u00e9", "ei": "\u00e9i", "eng": "\u00e9ng", "ek": "\u00e9g", "eu": "\u00e9u",
    "i": "i", "iu": "iu", "im": "im", "in": "in", "ing": "ing",
    "ip": "ib", "it": "id", "ik": "ig",
    "o": "o", "oi": "oi", "ou": "ou", "on": "on", "ong": "ong",
    "ot": "od", "ok": "og",
    "u": "u", "ui": "ui", "un": "un", "ung": "ung", "ut": "ud", "uk": "ug",
    "yu": "\u00fc", "yun": "\u00fcn", "yut": "\u00fcd",
    "oe": "\u00ea", "oeng": "\u00eang", "oek": "\u00eag",
    "eoi": "\u00eau", "eon": "\u00ean", "eot": "\u00ead",
    "m": "m", "ng": "ng",
}
I_FINALS = {"i", "iu", "im", "in", "ing", "ip", "it", "ik"}
YU_FINALS = {"yu", "yun", "yut"}
U_FINALS = {"u", "ui", "un", "ut"}
INITIALS = ("ng", "gw", "kw", "b", "p", "m", "f", "d", "t", "n", "l",
            "g", "k", "h", "z", "c", "s", "j", "w")

READING_FIX = {
    "\u8776": "dip6",   # 蝶 dip2 -> dip6
    "\u79bb": "lei4",   # 离 ci1 -> lei4
    "\u8bf7": "ceng2",  # 请 统一取白读
    "\u8acb": "ceng2",  # 請
    "\u5481": "gam3",   # 咁 一律读 gam3（词典有时给 gam2）
}

# 「只」作量词时读 zek3（词典默认给 zi2「只」= only）
NUM_BEFORE = set("一二三四五六七八九十两幾几数半呢嗰個个这這那每")


def jyutping_to_gwping(jy: str) -> str:
    if not jy:
        return ""
    jy = jy.strip().lower()
    tone = ""
    if jy[-1].isdigit():
        tone, body = jy[-1], jy[:-1]
    else:
        body = jy

    ini, fin = "", body
    for cand in INITIALS:
        if body.startswith(cand):
            ini, fin = cand, body[len(cand):]
            break

    base = FINAL_MAP.get(fin, fin)
    if ini == "j":
        out = base.replace("\u00fc", "yu") if fin in YU_FINALS else "y" + base
    elif ini in ("z", "c", "s"):
        if fin in I_FINALS or fin in YU_FINALS:
            out = {"z": "j", "c": "q", "s": "x"}[ini] + base.replace("\u00fc", "u")
        else:
            out = ini + base
    elif ini == "":
        if fin in YU_FINALS:
            out = base.replace("\u00fc", "yu")
        elif fin in I_FINALS:
            out = "y" + base
        elif fin in U_FINALS:
            out = "w" + base
        else:
            out = base
    else:
        out = ini + base
    return out + tone


def tokenize(line: str, scheme: str):
    """一字一 token；标点不单独发音，紧跟上一个音节，避免行尾出现「zi6 ,」。
    引号/括号只在汉字行保留，拼音行直接丢弃，避免出现「xi6「 sêu2」」这种断字。
    英文单词（Do Re Mi 之类）原样保留，不要和上一个音节粘在一起。"""
    toks = []
    prev = ""
    for word in line.split():
        if re.fullmatch(r"[A-Za-z0-9'’.\-]+", word):
            toks.append(word)
            prev = ""
            continue
        pairs = ToJyutping.get_jyutping_list(word)
        if len(pairs) >= 2:
            pairs = list(pairs)
            for i in range(len(pairs) - 1):
                if pairs[i][0] == "处" and pairs[i + 1][0] == "处":
                    pairs[i] = ("处", "cyu3")
                    pairs[i + 1] = ("处", "cyu3")
        for ch, jy in pairs:
            if not ch.strip():
                continue
            if ch in "「」『』（）()":
                continue
            if jy:
                if ch == "只" and prev in NUM_BEFORE:
                    jy = "zek3"
                elif ch == "下" and prev == "睇":
                    jy = "haa5"
                jy = READING_FIX.get(ch, jy)
                toks.append(jy if scheme == "jyutping" else jyutping_to_gwping(jy))
            elif toks:
                toks[-1] += ch
            else:
                toks.append(ch)
            prev = ch
    return toks


# ---------------------------------------------------------------- 字幕读写
CUE_T = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")


def parse_srt(text):
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [l for l in block.split("\n") if l.strip()]
        if len(lines) < 2 or "-->" not in lines[1]:
            continue
        cues.append((lines[0].strip(), lines[1].strip(), lines[2:]))
    return cues


def build(cues, scheme):
    """返回 [(start, end, [拼音行], [汉字行]), ...]"""
    out = []
    for _, times, lines in cues:
        zh, py = [], []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            zh.append(line)
            py.append(" ".join(tokenize(line, scheme)))
        if not zh:
            zh, py = [""], [""]
        start, end = [x.strip() for x in times.split("-->")]
        out.append((start, end, py, zh))
    return out


def to_srt(rows):
    chunks = []
    for i, (start, end, py, zh) in enumerate(rows, 1):
        body = "\n".join([x for x in py if x] + [x for x in zh if x])
        chunks.append(f"{i}\n{start} --> {end}\n{body}\n")
    return "\n".join(chunks)


def ass_time(t):
    h, m, s, ms = CUE_T.match(t).groups()
    return f"{int(h)}:{m}:{s}.{int(ms)//10:02d}"


MAX_PY_W = 1200  # 拼音行允许的最大宽度（1280 画布）
ZH_FS = 48       # 汉字字号（与样式表一致）
PY_FS = 29       # 拼音字号
POS = "top"      # top：字幕在画面上方（下方留给原片硬字幕）
W, H = 1280, 720
PY_BOTTOM, ZH_TOP = 31, 30   # 拼音按“底边”定位，缩字号时不会离汉字越远   # 行顶 y：拼音紧贴汉字上方

try:
    from PIL import ImageFont
    _PYF = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 100)
except Exception:
    _PYF = None


def py_width(s, fs):
    """估算 Arial 字符串在给定字号下的像素宽度。"""
    if _PYF is not None:
        return _PYF.getlength(s) * fs / 100.0
    return len(s) * fs * 0.55


_ASS_HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ZH,Microsoft YaHei,48,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,{zh_an},30,30,{zh_mv},1
Style: PY,Arial,29,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,{py_an},30,30,{py_mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ass_head(pos="top"):
    """top：拼音在上、汉字在下，整块贴画面顶部（下方留给原片硬字幕）。
    两行贴紧：拼音行盒底 ≈ 汉字行盒顶 - 4px，避免中间空一大条。"""
    if pos == "bottom":
        return _ASS_HEAD.format(zh_an=2, zh_mv=30, py_an=2, py_mv=92)
    return _ASS_HEAD.format(zh_an=8, zh_mv=21, py_an=8, py_mv=9)


ASS_HEAD = ass_head(POS)


def to_ass(rows):
    ev = []
    for start, end, py, zh in rows:
        rom = " ".join(x for x in py if x)
        text = "".join(x for x in zh if x)
        if not rom or not text:
            continue
        # 长句自动缩字号：按 Arial 实测宽度压到画面内，且不长于汉字行
        fs = PY_FS
        limit = min(MAX_PY_W, max(700, int(ZH_FS * len(text) * 1.1)))
        w = py_width(rom, fs)
        if w > limit:
            fs = max(24, int(fs * limit / w))
        # 拼音、汉字分成两条独立事件，各自居中（\N 拼在一起时 libass 会整体偏移）
        # 用 \pos 固定两行位置：libass 的碰撞检测会把第二行往下推，导致行距忽大忽小
        ev.append("Dialogue: 0,%s,%s,PY,,0,0,0,,{\\an2\\pos(%d,%d)\\fs%d}%s"
                  % (ass_time(start), ass_time(end), W // 2, PY_BOTTOM, fs, rom))
        ev.append("Dialogue: 0,%s,%s,ZH,,0,0,0,,{\\an8\\pos(%d,%d)}%s"
                  % (ass_time(start), ass_time(end), W // 2, ZH_TOP, text))
    return ASS_HEAD + "\n".join(ev) + "\n"


def main():
    global ASS_HEAD
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--scheme", choices=["gwping", "jyutping", "both"], default="gwping")
    ap.add_argument("--pos", choices=["top", "bottom"], default=POS)
    ap.add_argument("-o", "--outdir", default=None)
    args = ap.parse_args()

    ASS_HEAD = ass_head(args.pos)
    schemes = ["gwping", "jyutping"] if args.scheme == "both" else [args.scheme]
    label = {"gwping": "广拼版", "jyutping": "粤拼版"}
    done = 0
    for path in args.files:
        if not os.path.isfile(path):
            print(f"[跳过] {path}")
            continue
        with open(path, encoding="utf-8-sig") as f:
            cues = parse_srt(f.read())
        base = os.path.splitext(os.path.basename(path))[0]
        outdir = args.outdir or os.path.dirname(os.path.abspath(path))
        for sc in schemes:
            rows = build(cues, sc)
            srt_p = os.path.join(outdir, f"{base}_{label[sc]}.srt")
            ass_p = os.path.join(outdir, f"{base}_{label[sc]}.ass")
            with open(srt_p, "w", encoding="utf-8-sig") as f:
                f.write(to_srt(rows))
            with open(ass_p, "w", encoding="utf-8", newline="\n") as f:
                f.write(to_ass(rows))
            print(f"[完成] {len(cues)} 条 -> {os.path.basename(srt_p)} / .ass")
            done += 1
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
