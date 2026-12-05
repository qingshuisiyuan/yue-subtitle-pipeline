# -*- coding: utf-8 -*-
"""四层字幕装配：原片硬字幕（已有）+ 拼音 + 普通话 + 难词注释。

注释采用「对齐 + 色卡」混排：
  · 有明确对应词的（名词/动词/形容词）→ 普通话句里染色加下划线，
    正下方给「粤语写法 + 读音」，学习者靠位置就能对上；
  · 纯语法词（咗/嘅/㗎/係咁，普通话里没有对应字）→ 行尾挂一个色卡，
    实词暖黄、虚词蓝。

画面自上而下：
    普通话（画面上沿，核心词染色）
    对齐注音 / 色卡行
    ────────── 画面 ──────────
    拼音（紧贴原片硬字幕上沿）

final.json 每条：
  {"i":1,"yue":"系喺街尾嗰间打咗一阵","zh":"就是在街尾那家打了一阵",
   "key":{"yue":"嗰间","at":"那家"},
   "gloss":[{"yue":"咗","zh":"了","g":true}]}
  key.at 必须是 zh 里原样存在的片段；找不到自动降级成色卡。

用法：
  python tv_ass.py 悠02 --sub-top 609
输出：
  港剧工作区/<tag>/悠02_广拼版.ass / _粤拼版.ass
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
from add_pinyin import jyutping_to_gwping, tokenize  # noqa: E402

WORK = os.path.join(ROOT, "港剧工作区")
SPLIT = re.compile(r"[，、。！？；：,.?!;:]")

try:
    from PIL import ImageFont
    _ZH_F = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 100)
    _PY_F = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 100)
except Exception:
    _ZH_F = _PY_F = None

# libass 实际字宽比 PIL 估算窄，不校会整体偏移（实测标定）
ZK, PK = 0.747, 0.875

AMBER = "&H75C7FA&"
BLUE = "&HEBB785&"
GRAY = "&HAAA8A0&"
WHITE = "&HFFFFFF&"
BG_WARM = "&H1C2A3A&"
BG_COOL = "&H1C2E3A&"

# 一字多音按语境定
NEXT_FIX = {
    ("彈", "琴"): "taan4", ("弹", "琴"): "taan4",
    ("彈", "鋼"): "taan4", ("弹", "钢"): "taan4",
    ("彈", "吉"): "taan4", ("弹", "吉"): "taan4",
    ("彈", "結"): "taan4", ("弹", "结"): "taan4",
    ("彈", "珠"): "daan6", ("弹", "珠"): "daan6",
    ("彈", "得"): "taan4", ("弹", "得"): "taan4",
}
PREV_FIX = {("咪", "系"): "mai6", ("咪", "係"): "mai6", ("咪", "以"): "mai6"}
TAIL_FIX = {("下", "撞"): "haa5", ("下", "睇"): "haa5", ("下", "試"): "haa5",
            ("下", "试"): "haa5", ("下", "等"): "haa5"}
END_FIX = {"咯": "lo1"}
CHAR_FIX = {"系": "hai6", "係": "hai6"}


def cw(ch, fs):
    if _PY_F is None or _ZH_F is None:
        return fs
    if ord(ch) < 0x2E80:
        return _PY_F.getlength(ch) * fs / 100.0 * PK
    return _ZH_F.getlength(ch) * fs / 100.0 * ZK


def tw(s, fs):
    return sum(cw(c, fs) for c in s)


def ass_time(t):
    ms = int(round(float(t) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h}:{m:02d}:{s:02d}.{ms // 10:02d}"


def py_tokens(text, scheme):
    """一字一音节，标点断开处不加音，顺带按语境修正多音字。"""
    toks = []
    for part in SPLIT.split(text):
        part = part.strip()
        if not part:
            continue
        ts = tokenize(part, scheme)

        def cv(jy):
            return jyutping_to_gwping(jy) if scheme == "gwping" else jy

        if len(ts) == len(part):
            for k, ch in enumerate(part):
                nxt = part[k + 1] if k + 1 < len(part) else ""
                if ch in CHAR_FIX:
                    ts[k] = cv(CHAR_FIX[ch])
                elif (ch, nxt) in NEXT_FIX:
                    ts[k] = cv(NEXT_FIX[(ch, nxt)])
                elif ch == "咪" and ((k > 0 and (ch, part[k - 1]) in PREV_FIX)
                                    or len(part) == 1):
                    ts[k] = cv("mai6")
                elif ch == "下" and k > 0 and (ch, part[k - 1]) in TAIL_FIX:
                    ts[k] = cv("haa5")
                elif ch in END_FIX and k == len(part) - 1:
                    ts[k] = cv(END_FIX[ch])
        toks.extend(ts)
        # 混合拉丁词（如 kiss咯）时 len(ts)!=len(part)，上面的按字修正不触发；
        # 这里补做句末语气字修正，保证「咯」读 lo1 而非 gog1。
        if ts and part and part[-1] in END_FIX:
            toks[-1] = cv(END_FIX[part[-1]])
    return toks


def py_of(text, scheme):
    return " ".join(py_tokens(text, scheme))


def rr(x, y, ww, h, r):
    k = 0.5523 * r
    return (f"m {x + r} {y} l {x + ww - r} {y} "
            f"b {x + ww - r + k} {y} {x + ww} {y + r - k} {x + ww} {y + r} "
            f"l {x + ww} {y + h - r} "
            f"b {x + ww} {y + h - r + k} {x + ww - r + k} {y + h} {x + ww - r} {y + h} "
            f"l {x + r} {y + h} "
            f"b {x + r - k} {y + h} {x} {y + h - r + k} {x} {y + h - r} "
            f"l {x} {y + r} b {x} {y + r - k} {x + r - k} {y} {x + r} {y}")


HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ZH,Microsoft YaHei,{zh_fs},&H00FFFFFF,&H000000FF,&H00000000,&H7F000000,0,0,0,0,100,100,0.6,0,1,2.4,1.2,8,30,30,0,1
Style: NOTE,Microsoft YaHei,{note_fs},&H00ECEAE3,&H000000FF,&H00000000,&H7F000000,0,0,0,0,100,100,0.3,0,1,2.0,0.8,8,30,30,0,1
Style: PY,Arial,{py_fs},&H00FFFFFF,&H000000FF,&H00000000,&H7F000000,0,0,0,0,100,100,0,0,1,2.2,1,2,30,30,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def wrap_zh(text, fs, maxw):
    if tw(text, fs) <= maxw:
        return [text]
    best, best_score = None, -1
    for i, ch in enumerate(text[:-1]):
        if ch in "，、；：,!;:":
            score = 1.0 - abs((i + 1) / len(text) - 0.5)
            if score > best_score:
                best, best_score = i + 1, score
    if best is None:
        best = len(text) // 2
    return [text[:best].rstrip("，、；：,"), text[best:].lstrip("，、；：,")]


def build(lines, scheme, W, H, sub_top, out_path):
    s = H / 720.0
    zh_fs = int(34 * s)
    note_fs = int(27 * s)
    read_fs = int(17 * s)
    c_fs, c_rd, c_zh = int(26 * s), int(16 * s), int(22 * s)
    py_fs = int(28 * s)
    zh_y = int(24 * s)
    row1 = zh_y + int(zh_fs * 1.28)
    row2 = row1 + int(38 * s)
    maxw = int(W * 0.92)
    head = HEAD.format(w=W, h=H, zh_fs=zh_fs, note_fs=note_fs, py_fs=py_fs)
    cx = W // 2
    ev = []

    for ln in lines:
        st, et = ass_time(ln["start"]), ass_time(ln["end"])
        zh = ln["zh"]
        rows_zh = wrap_zh(zh, zh_fs, maxw)
        # key 可以是单个对象，也可以是数组（一句话前后两段都要对齐注音时）
        raw = ln.get("key") or {}
        keys = raw if isinstance(raw, list) else [raw]
        valid = []
        used = []
        for k in keys:
            ky, at = k.get("yue", ""), k.get("at", "")
            if not (ky and at and at in zh) or len(rows_zh) != 1:
                continue
            pos = zh.find(at, used[-1] if used else 0)
            if pos < 0:
                continue
            valid.append((ky, at, pos))
            used.append(pos + len(at))
        # ① 普通话：每一段对应词都染色加下划线
        if valid:
            x0 = cx - tw(zh, zh_fs) / 2
            text = zh[:valid[0][2]]
            for n, (ky, at, pos) in enumerate(valid):
                text += "{\\c%s}%s{\\c%s}" % (AMBER, at, WHITE)
                nxt = valid[n + 1][2] if n + 1 < len(valid) else len(zh)
                text += zh[pos + len(at):nxt]
            ev.append("Dialogue: 0,%s,%s,ZH,,0,0,0,,{\\an8\\pos(%d,%d)}%s"
                      % (st, et, cx, zh_y, text))
            uy = zh_y + int(zh_fs * 1.12)
            for ky, at, pos in valid:
                ax0 = x0 + tw(zh[:pos], zh_fs)
                ev.append("Dialogue: 1,%s,%s,PY,,0,0,0,,"
                          "{\\an7\\pos(%.1f,%d)\\p1\\bord0\\shad0\\1c%s}%s{\\p0}"
                          % (st, et, ax0, uy, AMBER,
                             "m 0 0 l %.1f 0 l %.1f %.1f l 0 %.1f l 0 0"
                             % (tw(at, zh_fs), tw(at, zh_fs), 2.6 * s, 2.6 * s)))
        else:
            for k, r in enumerate(rows_zh):
                ev.append("Dialogue: 0,%s,%s,ZH,,0,0,0,,{\\an8\\pos(%d,%d)\\fs%d}%s"
                          % (st, et, cx, zh_y + int(k * zh_fs * 1.22), zh_fs, r))

        # ② 对齐注音：词头压在锚点正中，读音向右延伸；同排撞车就下一排
        row_used = []
        for ky, at, pos in valid:
            anchor = x0 + tw(zh[:pos], zh_fs) + tw(at, zh_fs) / 2
            head_w = tw(ky, note_fs)
            left = anchor - head_w / 2
            right = left + head_w + tw(py_of(ky, scheme), read_fs)
            y = row1
            while any(right > L - 6 * s and left < R + 6 * s and abs(y - yy) < 30 * s
                      for L, R, yy in row_used):
                y += int(30 * s)
            row_used.append((left, right, y))
            ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,{\\an7\\pos(%.1f,%d)\\fs%d\\c%s}%s"
                      % (st, et, left, y, note_fs, AMBER, ky))
            ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,"
                      "{\\an7\\pos(%.1f,%d)\\fnArial\\fs%d\\c%s}\u00a0%s"
                      % (st, et, left + head_w, y + 5 * s, read_fs, GRAY,
                         py_of(ky, scheme)))

        # ③ 色卡：语法词没有对应字，挂在下一行
        chips = [g for g in (ln.get("gloss") or []) if g.get("yue")][:3]
        if chips:
            parts = []
            for g in chips:
                w1 = tw(g["yue"], c_fs)
                wr = tw(" " + py_of(g["yue"], scheme), c_rd)
                wz = tw("＝" + g.get("zh", ""), c_zh)
                parts.append((g, w1, wr, wz, w1 + 9 * s + wr + 9 * s + wz))
            gap, pad = 16 * s, 18 * s
            total = sum(p[4] + pad * 2 for p in parts) + gap * (len(parts) - 1)
            x = cx - total / 2
            y = (max([r[2] for r in row_used], default=row1) + int(42 * s)
                 if valid else row1)
            for g, w1, wr, wz, twd in parts:
                bw = twd + pad * 2
                bg = BG_COOL if g.get("g") else BG_WARM
                ev.append("Dialogue: 1,%s,%s,NOTE,,0,0,0,,"
                          "{\\an7\\pos(%.1f,%.1f)\\p1\\bord0\\shad0\\1c%s\\1a&H28&}"
                          % (st, et, x, y - 9 * s, bg) + rr(0, 0, bw, 46 * s, 23 * s) + "{\\p0}")
                color = BLUE if g.get("g") else AMBER
                xt = x + pad
                ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,{\\an7\\pos(%.1f,%d)\\fs%d\\c%s}%s"
                          % (st, et, xt, y, c_fs, color, g["yue"]))
                xt += w1 + 9 * s
                ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,"
                          "{\\an7\\pos(%.1f,%d)\\fnArial\\fs%d\\c%s}%s"
                          % (st, et, xt, y + 4 * s, c_rd, GRAY, py_of(g["yue"], scheme)))
                xt += wr + 9 * s
                ev.append("Dialogue: 2,%s,%s,NOTE,,0,0,0,,{\\an7\\pos(%.1f,%d)\\fs%d\\c%s}＝%s"
                          % (st, et, xt, y, c_zh, WHITE, g.get("zh", "")))
                x += bw + gap

        # ④ 拼音（紧贴硬字幕上沿）
        rom = py_of(ln["yue"], scheme)
        if rom:
            top = sub_top + int(ln.get("y") or 28)
            fs = py_fs
            if tw(rom, fs) > maxw:
                fs = max(int(20 * s), int(fs * maxw / tw(rom, fs)))
            ev.append("Dialogue: 0,%s,%s,PY,,0,0,0,,{\\an2\\pos(%d,%d)\\fs%d}%s"
                      % (st, et, cx, top - int(7 * s), fs, rom))

    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + "\n".join(ev) + "\n")
    return len(ev)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tag")
    ap.add_argument("--final", default="final.json")
    ap.add_argument("--w", type=int, default=1280)
    ap.add_argument("--h", type=int, default=720)
    ap.add_argument("--sub-top", type=int, default=606, help="硬字幕带顶边（绝对 y）")
    ap.add_argument("--scheme", choices=["both", "gwping", "jyutping"], default="both")
    args = ap.parse_args()

    d = os.path.join(WORK, args.tag)
    cues = json.load(open(os.path.join(d, "cues.json"), encoding="utf-8"))
    # 时间必须取融合后的 lines：final.json 的 i 是 lines 的编号，不是 OCR cues 的。
    # cues 通常比 lines 多（合并/去碎片），按 i 直接索引 cues 会整体错位。
    srcs = json.load(open(os.path.join(d, "lines.json"), encoding="utf-8"))
    lines = json.load(open(os.path.join(d, args.final), encoding="utf-8"))
    if len(srcs) != len(lines):
        print(f"[警告] lines {len(srcs)} 条 / final {len(lines)} 条，按 i 对齐可能有缺口",
              file=sys.stderr)
    by_i = {x["i"]: x for x in srcs}
    for ln in lines:
        c = by_i.get(ln["i"])
        if c is None:
            c = min(srcs, key=lambda s: abs(s["start"] - ln.get("start", 0)), default={})
        ln["start"] = c.get("start", ln.get("start", 0))
        ln["end"] = c.get("end", ln.get("end", 0))
        ci = c.get("cue")
        if ci is not None and 0 <= ci < len(cues):
            ln["y"] = cues[ci].get("y", 28)
        else:  # 旧 lines 没带 cue 字段：按时间找最近的 OCR 条取字幕带坐标
            near = min(cues, key=lambda q: abs(q["start"] - ln["start"]), default={})
            ln["y"] = near.get("y", 28)

    schemes = ["gwping", "jyutping"] if args.scheme == "both" else [args.scheme]
    label = {"gwping": "广拼版", "jyutping": "粤拼版"}
    for sc in schemes:
        out = os.path.join(d, f"{args.tag}_{label[sc]}.ass")
        n = build(lines, sc, args.w, args.h, args.sub_top, out)
        print(f"[完成] {label[sc]}: {len(lines)} 条 / {n} 个事件 -> {os.path.basename(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
