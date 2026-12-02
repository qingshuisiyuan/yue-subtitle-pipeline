# -*- coding: utf-8 -*-
"""auto_sub.py —— 本地听写：视频 → 粤语口语字幕（汉字草稿），交 WorkBuddy agent 逐句定稿

一条命令跑完「听」的部分，不联网、不花 token：
  1. 抽音轨
  2. 画面硬字幕 OCR（有就当「内容提示」，没有就跳过）
  3. VAD 切段 + Qwen3-ASR 逐段听写（把提示塞进 system prompt）
  4. 草稿整理（简繁统一 / 常见错字 / 碎句合并），**不做本地模型校对**
  5. 断句成字幕条 → <集名>.srt（草稿）
  6. 出待校对卡片，等 WorkBuddy agent 逐句定稿

定稿之后才做注音、出片：
  _work/final/NN.txt → txt2srt.py NN → add_pinyin.py "<集名>.srt" --scheme both → build_videos.py NN

用法：
  python auto_sub.py                 # 处理当前目录下所有含 mp4 的子文件夹（已有 srt 自动跳过）
  python auto_sub.py 11 12 13        # 只做这几集
  python auto_sub.py "D:/片子/a.mp4" # 单个视频（也支持 .mkv）
  python auto_sub.py --tag-prefix 史 "进行中/看動畫_學歷史_粵語_"  # 多片库并存时用前缀隔开编号
  python auto_sub.py --force 11      # 重做
  python auto_sub.py --pinyin 11     # 旧行为：额外出广拼版 srt/ass（默认不出）
  python auto_sub.py --ollama 11     # 旧行为：启用本地 ollama 校对（默认关闭）

产出（每集目录内）：
  <集名>.srt                汉字草稿（待 WorkBuddy agent 定稿）
  _work/<集号>/report.txt   逐条对照（ASR | 草稿 | 硬字幕参照），方便抽查

依赖（都已装好）：ffmpeg、torch+transformers、rapidocr_onnxruntime(GPU)、opencc、ToJyutping
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(ROOT, "_work")
sys.path.insert(0, ROOT)
from check_av import describe as av_check  # noqa: E402  音画时长闸门（第一步）
_ASR_LOCAL = os.path.join(ROOT, "models", "Qwen3-ASR-1.7B-hf")
ASR_MODEL = (os.environ.get("QWEN_ASR_MODEL")
             or (_ASR_LOCAL if os.path.isdir(_ASR_LOCAL) else "Qwen/Qwen3-ASR-1.7B"))
CJK = re.compile(r"[\u3400-\u9fff]")
# 可识别的视频容器：老片库是 mp4，新片库（學歷史 / 讀名篇）大量是 mkv
VIDEO_EXTS = (".mp4", ".mkv", ".m4v", ".mov")


def is_video(name):
    return name.lower().endswith(VIDEO_EXTS) and ".part" not in name
try:
    from opencc import OpenCC as _OpenCC
    _CC = _OpenCC("t2s")
except Exception:
    _CC = None
PY = sys.executable or "python"

# 硬字幕里「這一集的部首是「X」字」
RADICAL = re.compile(r"部首[是係]?\s*[「『\"']?([\u3400-\u9fff])[」』\"']?\s*字")

# 常见同音错字（可自行追加；在 LLM 之后按字面替换）
FIXES = {
    "左鬼住晒": "阻鬼住晒",
    "步手": "部首",
    "食华人": "识话人",
    "食華人": "识话人",
    "粒牙": "甩牙",
    "噶": "㗎",
    "㖞": "喎",
    "嘅嘛": "啫嘛",
    # 片名常被听错
    "小鱼自由乐": "小鱼字游乐",
    "小魚自由樂": "小鱼字游乐",
    "小鱼自由落": "小鱼字游乐",
    "小魚自由落": "小鱼字游乐",
    "小鱼自由啦": "小鱼字游乐",
    "小魚自由啦": "小鱼字游乐",
    "小圆自由啦": "小鱼字游乐",
    "大雄校长": "大熊校长",
    "大雄校長": "大熊校长",
}


def load_glossary():
    """glossary.txt：每行「错 <TAB> 对」，用于人名/专名等固定改法。"""
    p = os.path.join(ROOT, "glossary.txt")
    if not os.path.exists(p):
        return
    for ln in open(p, encoding="utf-8"):
        ln = ln.rstrip("\n")
        if not ln or ln.startswith("#") or "\t" not in ln:
            continue
        a, b = ln.split("\t", 1)
        FIXES[a.strip()] = b.strip()


load_glossary()


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


# ------------------------------------------------------------------ 视频 / 音频
def probe_size(video):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                          "-show_entries", "stream=width,height", "-of", "csv=p=0", video],
                         capture_output=True, text=True).stdout.strip()
    w, h = [int(x) for x in out.split(",")[:2]]
    return w, h


def read_wav(path):
    with wave.open(path, "rb") as f:
        sr = f.getframerate()
        data = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0, sr


def extract_wav(video, path):
    run(["ffmpeg", "-v", "error", "-y", "-i", video, "-ac", "1", "-ar", "16000", "-vn", path])


def split_on_silence(wav, sr, min_silence=0.45, min_len=0.35, max_len=8.0, pad=0.25):
    hop = int(0.02 * sr)
    n = len(wav) // hop
    if n < 10:
        return []
    rms = np.array([np.sqrt((wav[i * hop:(i + 1) * hop] ** 2).mean()) for i in range(n)])
    db = 20 * np.log10(rms + 1e-8)
    thr = min(np.percentile(db, 20) + 6, np.percentile(db, 50) - 6)
    voice = db > thr
    gap = int(min_silence / 0.02)

    segs, i = [], 0
    while i < n:
        if voice[i]:
            j, silence = i, 0
            while j < n:
                if voice[j]:
                    silence = 0
                else:
                    silence += 1
                    if silence >= gap:
                        break
                j += 1
            segs.append([i * hop / sr, (j - silence) * hop / sr])
            i = j
        else:
            i += 1

    out = []
    for s, e in segs:
        if out and s - out[-1][1] < 0.35 and e - out[-1][0] <= max_len:
            out[-1][1] = e
        else:
            out.append([s, e])
    res = []
    for s, e in out:
        if e - s >= min_len:
            res.append([max(0.0, s - pad), min(len(wav) / sr, e + pad)])
    final = []
    for s, e in res:
        while e - s > max_len:
            final.append([s, s + max_len])
            s += max_len
        final.append([s, e])
    return final


# ------------------------------------------------------------------ 硬字幕 OCR
class Ocr:
    def __init__(self):
        import torch
        os.add_dll_directory(os.path.join(os.path.dirname(torch.__file__), "lib"))
        from rapidocr_onnxruntime import RapidOCR

        self.engine = RapidOCR(det_use_cuda=True, cls_use_cuda=True, rec_use_cuda=True)

    def frame(self, path, top, bot, w, scale):
        from PIL import Image

        a = np.array(Image.open(path).convert("RGB"))[top:bot]
        big = np.array(Image.fromarray(a).resize((int(w * scale), int((bot - top) * scale))))
        res, _ = self.engine(big, use_cls=False)
        parts = []
        for box, text, score in (res or []):
            if score < 0.45:
                continue
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            if not (0.15 * w < (min(xs) + max(xs)) / 2 < 0.85 * w):
                continue
            if min(ys) < 3 or max(ys) > (bot - top) - 2:
                continue
            parts.append((min(xs), text))
        parts.sort()
        return "".join(t for _, t in parts).strip()


def ocr_video(video, fps=1.2):
    """返回 [(start,end,text)]；没有硬字幕就返回空列表。"""
    w, h = probe_size(video)
    # 老片硬字幕在 78%–95%；「讀名篇」这批字幕贴得更低（约 88%–96%），
    # 95% 会把字底切掉导致 RapidOCR 整行丢弃，因此统一放宽到 98%。
    top, bot = int(h * 0.78), int(h * 0.98)      # 720p → 562..706
    scale = 2560.0 / w
    eng = Ocr()
    cues = []
    with tempfile.TemporaryDirectory() as tmp:
        run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", f"fps={fps}",
             "-q:v", "2", os.path.join(tmp, "f_%05d.jpg")])
        names = sorted(f for f in os.listdir(tmp) if f.startswith("f_"))
        rows = []
        for i, n in enumerate(names):
            t = round(i / fps, 2)
            txt = eng.frame(os.path.join(tmp, n), top, bot, w, scale)
            if txt:
                rows.append((t, txt))
    for t, txt in rows:
        if cues and cues[-1]["text"] == txt and t - cues[-1]["end"] < 1.8:
            cues[-1]["end"] = round(t + 1 / fps, 2)
        else:
            cues.append({"start": t, "end": round(t + 1 / fps, 2), "text": txt})
    return cues


# ------------------------------------------------------------------ ASR
class Recognizer:
    def __init__(self, model_path):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
        import torch
        from transformers import AutoProcessor, Qwen3ASRForConditionalGeneration
        from transformers.utils import logging as hf_logging

        hf_logging.set_verbosity_error()
        self.torch = torch
        self.processor = AutoProcessor.from_pretrained(model_path, local_files_only=True)
        self.model = Qwen3ASRForConditionalGeneration.from_pretrained(
            model_path, dtype=torch.bfloat16, device_map="cuda", local_files_only=True).eval()

    def __call__(self, audio, ref="", radical=""):
        ctx = "請用香港粵語口語逐字轉寫，保留語氣詞（嘅、係、唔、哋、咗、喇、喎、囉、呀）。"
        if radical:
            ctx += f"本集部首字是「{radical}」。"
        if ref:
            ctx += "只轉寫真正聽到的語音，不要照抄參考文字。參考（書面語，只供理解內容）：" + ref
        else:
            ctx += "只轉寫真正聽到的語音。"
        msgs = [{"role": "system", "content": [{"type": "text", "text": ctx}]},
                {"role": "user", "content": [{"type": "audio", "audio": audio}]}]
        inp = self.processor.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True,
                                                 return_dict=True, sampling_rate=16000)
        inp = {k: v.to("cuda") for k, v in inp.items() if hasattr(v, "to")}
        inp["input_features"] = inp["input_features"].to(self.torch.bfloat16)
        with self.torch.inference_mode():
            out = self.model.generate(**inp, max_new_tokens=200, do_sample=False)
        t = self.processor.batch_decode(out[:, inp["input_ids"].shape[1]:], skip_special_tokens=True)[0]
        t = re.sub(r"^language \w+", "", t).replace("<asr_text>", "").replace("</asr_text>", "")
        return t.strip()


def norm(s):
    if _CC:
        s = _CC.convert(s)          # 硬字幕是繁体、听写是简体，先统一再比
    return re.sub(r"[\s\u3000~～·、，。！？!?\-—…「」『』“”\"'（）()：:；;]", "", s)


def overlap(a, b):
    A = set(norm(a))
    return len(A & set(norm(b))) / len(A) if A else 0.0


# ------------------------------------------------------------------ LLM 校对
SYS_PROMPT = """你系粤语字幕校对员。输入系机器听写的粤语（可能有同音错字），另附硬字幕的书面语作意思参考。
请输出订正后的香港粤语口语字幕，规则：
1 简体字；用 嘅 系 唔 哋 咗 冇 咁 睇 佢 嚟 啲 嗰 喎 呀 啦。
2 参考只用来判断意思，唔好照抄书面语（「不用怕」→「唔使惊」，「十分」→「好」）。
3 同音错字按意思改返正字。唔好扩写、唔好加原文冇嘅字、唔好合并两句做一句、唔好删减内容。
4 只输出一行字幕，唔要解释、唔要引号、唔要编号。

例1
听写：行开啦，左鬼住晒。
参考：走開啦！礙手礙腳！
输出：行开啦！阻鬼住晒！

例2
听写：阿仔，你呢啲咩係食華人唔識話字？
参考：兒子啊！你這樣只會说别人，不懂得反省自己
输出：阿仔，你净系识话人，唔识话自己㗎？

例3
听写：我跳唔到喎，你咁肥都跳唔到啦，唔準笑，你哋。
参考：我跳不上去／你這肥當然跳不上來啊！不許笑！
输出：我跳唔到喎。你咁肥，当然跳唔到啦！唔准笑，你哋！"""


class Llm:
    def __init__(self, model, url="http://127.0.0.1:11434", ctx=4096):
        self.model, self.url, self.ctx = model, url, ctx
        self.ok = self._ping()

    def _ping(self):
        try:
            urllib.request.urlopen(self.url + "/api/tags", timeout=2).read()
            return True
        except Exception:
            return False

    def __call__(self, text, ref="", sys_prompt=None):
        body = {"model": self.model, "stream": False, "think": False, "keep_alive": "30m",
                "messages": [{"role": "system", "content": sys_prompt or SYS_PROMPT},
                             {"role": "user", "content": f"听写：{text}\n参考：{ref or '（无）'}\n输出："}],
                "options": {"temperature": 0, "num_predict": 160, "num_ctx": self.ctx}}
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(req, timeout=120))
        return d["message"]["content"].strip()


def polish(text, ref, llm):
    """LLM 校对 + 校验；改坏了就退回原文。"""
    if not llm or not llm.ok or not text:
        return text, "asr"
    try:
        out = llm(text, ref)
    except Exception:
        return text, "asr"
    out = re.sub(r"^(输出[:：]?|字幕[:：]?)", "", out).strip().strip("\"'“”")
    out = out.replace("\n", " ").strip()
    out = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", out)  # 中文之间多余空格
    if not CJK.search(out):
        return text, "asr"
    r = len(norm(out)) / max(1, len(norm(text)))
    if not (0.75 <= r <= 1.3) or overlap(out, text) < 0.6:
        return text, "asr"
    if len(norm(out)) > len(norm(text)) + max(3, int(0.15 * len(norm(text)))):
        return text, "asr"        # 明显加料，不用
    return out, "llm"


TRANS_SYS = """把粵語節目的書面語字幕改寫成香港粵語口語（简体字）。
要求：保留原意同語氣；用 嘅 系 唔 哋 咗 冇 咁 睇 佢 嚟 啲 嗰；只輸出一行，唔要解釋。
例：書面「他們正在向我們揮手啊」→ 口語「佢哋同我哋揮手啊！」
例：書面「你的肚子爆炸了」→ 口語「你個肚爆咗啊！」"""


def translate_ref(ref, llm):
    """ASR 听不到、但画面有硬字幕时，用模型把書面語转成口语兜底。"""
    if not llm or not llm.ok or not ref:
        return ""
    try:
        body = {"model": llm.model, "stream": False, "think": False, "keep_alive": "30m",
                "messages": [{"role": "system", "content": TRANS_SYS},
                             {"role": "user", "content": ref}],
                "options": {"temperature": 0, "num_predict": 160, "num_ctx": llm.ctx}}
        req = urllib.request.Request(llm.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        out = json.load(urllib.request.urlopen(req, timeout=120))["message"]["content"]
    except Exception:
        return ""
    out = out.replace("\n", " ").strip().strip("\"'“”")
    out = re.sub(r"^(输出[:：]?|字幕[:：]?|听写[:：]?)", "", out).strip()
    if not CJK.search(out) or not (0.5 <= len(norm(out)) / max(1, len(norm(ref))) <= 2.2):
        return ""
    return out


def apply_fixes(s):
    for a, b in FIXES.items():
        s = s.replace(a, b)
    return s


# ------------------------------------------------------------------ 断句 / 出字幕
END = "。！？"
PAUSE = "，、；："


def ts(t):
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_cues(rows, max_chars=18):
    """rows: [{start,end,text}] → 一条一句的字幕，时间按字数摊分。"""
    cues = []
    for r in rows:
        text = (r["final"] if "final" in r else r.get("text", "")).strip()
        if not text:
            continue
        parts, cur = [], ""
        for ch in text:
            cur += ch
            if ch in END or ch in PAUSE:
                parts.append(cur)
                cur = ""
        if cur:
            parts.append(cur)
        parts = [x for x in parts if CJK.search(x)]
        # 光秃秃的连词/语气词（如「因为」「同」）并到下一句，别单独成条
        i = 0
        while i < len(parts):
            q = parts[i]
            if len(norm(q)) <= 3 and q[-1] not in END + PAUSE:
                if i + 1 < len(parts):
                    parts[i + 1] = q + parts[i + 1]
                    parts.pop(i)
                    continue
                if i > 0:                       # 句尾的孤零零连词，贴回上一句
                    parts[i - 1] += q
                    parts.pop(i)
                    continue
            i += 1
        # 合并过短的句子
        merged = []
        for p in parts:
            if merged and len(merged[-1]) + len(p) <= max_chars and len(merged[-1]) < 6:
                merged[-1] += p
            else:
                merged.append(p)
        # 砍过长的句子
        final = []
        for p in merged:
            while len(p) > max_chars:
                cut = max(p.rfind("，", 0, max_chars), p.rfind("、", 0, max_chars))
                if cut < 4:
                    cut = max_chars - 1
                final.append(p[:cut + 1])
                p = p[cut + 1:]
            if p:
                if final and not CJK.search(p):      # 只剩标点，贴回上一条
                    final[-1] += p
                else:
                    final.append(p)
        total = sum(len(x) for x in final) or 1
        span = max(0.6, r["end"] - r["start"])
        t = r["start"]
        for ln in final:
            d = span * len(ln) / total
            cues.append([round(t, 2), round(t + d, 2), ln])
            t += d
    # 修重叠 / 太短
    fixed = []
    for i, (a, b, txt) in enumerate(cues):
        if fixed and a < fixed[-1][1]:
            a = fixed[-1][1] + 0.02
        b = max(b, a + 0.8)
        if i + 1 < len(cues) and b > cues[i + 1][0]:
            b = max(a + 0.6, cues[i + 1][0] - 0.04)
        fixed.append([round(a, 2), round(b, 2), txt])
    return fixed


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, (a, b, txt) in enumerate(cues, 1):
            f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{txt}\n\n")


def backup_old(paths):
    exist = [p for p in paths if os.path.exists(p)]
    if not exist:
        return None
    d = os.path.join(ROOT, "备份", time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    for p in exist:
        shutil.copy2(p, os.path.join(d, os.path.basename(p)))
    return d


# ------------------------------------------------------------------ 主流程
def find_jobs(sel, force, regen=False, prefix=""):
    jobs = []
    for name in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, name)
        if not os.path.isdir(p) or name.startswith(("_", "备份", ".")):
            continue
        if sel and name[:2] not in sel and name not in sel:
            continue
        vids = [f for f in os.listdir(p) if is_video(f)]
        if not vids:
            continue
        vids.sort(key=lambda f: os.path.getsize(os.path.join(p, f)), reverse=True)
        v = os.path.join(p, vids[0])
        done = os.path.exists(os.path.join(p, os.path.splitext(vids[0])[0] + ".srt"))
        if done and not force and not regen:
            log(f"跳过（已有成品）：{name[:12]}")
            continue
        jobs.append((prefix + (name[:2] if name[:2].isdigit() else name), v, p))
    return jobs



PENDING = os.path.join(WORK, "待校对")
FRESH_OCR = set()          # 预跑阶段已 OCR 过的集号（--force 下也别再 OCR 一遍）


def mark_pending(tag, base, n_cues, n_flagged, llm_used, video_file=None):
    """跑完一集留个待办卡片：下次会话里助手（或自动化）照着它接手校对。"""
    os.makedirs(PENDING, exist_ok=True)
    p = os.path.join(PENDING, f"{tag}.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write(f"# {tag} 待校对\n\n")
        f.write(f"- 视频：{os.path.basename(video_file) if video_file else base + '.mp4'}\n")
        f.write(f"- 现有字幕：{n_cues} 条（{'自动校对过' if llm_used else '纯 ASR 未校对'}）\n")
        f.write(f"- 可疑行：{n_flagged} 条\n")
        f.write(f"- 对照表：_work/{tag}/report.txt\n")
        f.write(f"- 定稿写到：_work/final/{tag}.txt（每行 `起 止 文本`）\n")
        f.write(f"- 出片：python txt2srt.py {tag} && python add_pinyin.py \"<集名>.srt\" --scheme both && python build_videos.py {tag}\n\n")
        f.write("改完 SRT 后本卡片会自动删除。\n")
    idx = os.path.join(PENDING, "index.md")
    items = sorted(x for x in os.listdir(PENDING) if x.endswith(".md") and x != "index.md")
    with open(idx, "w", encoding="utf-8") as f:
        f.write("# 待校对队列\n\n" if items else "# 待校对队列\n\n（空）\n")
        for it in items:
            f.write(f"- [{it[:-3]}]({it})\n")


def pre_ocr_all(jobs, args):
    """多集时先把硬字幕 OCR 并行跑完，再进 ASR。

    为什么要分阶段：单路 OCR 只占 ~35% GPU / ~25% CPU，2–3 路并发能明显省时间；
    但 ASR 几乎吃满显存，OCR 和 ASR 同时跑会爆显存，所以必须先把 OCR 全部落盘，
    再加载 ASR 模型逐集听写。这里只是填充 _work/NN/hard.json，process() 会直接复用。
    """
    workers = max(1, int(args.ocr_workers))
    todo = []
    for tag, video, _ in jobs:
        hard_p = os.path.join(WORK, tag, "hard.json")
        os.makedirs(os.path.dirname(hard_p), exist_ok=True)
        if os.path.exists(hard_p) and not args.force:
            continue
        todo.append((tag, video, hard_p))
    if len(todo) < 2 or workers == 1:
        return                      # 单集 / 单线程：交给 process() 顺带做，省一次加载

    n = min(workers, len(todo))
    log(f"OCR 预跑：{len(todo)} 集，{n} 路并行（OCR 不吃满 GPU，ASR 稍后单独跑）")

    def one(item):
        tag, video, hard_p = item
        t = time.time()
        hard = ocr_video(video, args.ocr_fps)
        json.dump(hard, open(hard_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        FRESH_OCR.add(tag)
        log(f"[{tag}] OCR 完成 {len(hard)} 条，{time.time() - t:.0f}s")

    with ThreadPoolExecutor(max_workers=n) as ex:
        futs = {ex.submit(one, it): it[0] for it in todo}
        for fu in as_completed(futs):
            try:
                fu.result()
            except Exception as e:
                log(f"[{futs[fu]}] OCR 预跑失败（留给单集重试）：{e}")


def process(job, args, asr, llm):
    tag, video, folder = job
    base = os.path.splitext(os.path.basename(video))[0]
    work = os.path.join(WORK, tag)
    os.makedirs(work, exist_ok=True)
    t0 = time.time()

    # 1) 硬字幕
    hard_p = os.path.join(work, "hard.json")
    if os.path.exists(hard_p) and (not args.force or tag in FRESH_OCR):
        hard = json.load(open(hard_p, encoding="utf-8"))
    else:
        log(f"[{tag}] OCR 硬字幕…")
        hard = ocr_video(video)
        json.dump(hard, open(hard_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    chars = sum(len(h["text"]) for h in hard)
    have_ref = len(hard) >= 5 and chars >= 30
    radical = ""
    for h in hard:
        m = RADICAL.search(h["text"])
        if m:
            radical = m.group(1)
            break
    log(f"[{tag}] 硬字幕 {len(hard)} 条 / {chars} 字" + (f"，部首「{radical}」" if radical else "")
        + ("" if have_ref else "（当作没有硬字幕，不做参照）"))

    # 2) ASR
    asr_p = os.path.join(work, "asr.json")
    if os.path.exists(asr_p) and not args.force:
        rows = json.load(open(asr_p, encoding="utf-8"))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            wp = os.path.join(tmp, "a.wav")
            extract_wav(video, wp)
            wav, sr = read_wav(wp)
        segs = split_on_silence(wav, sr)
        rows = []
        for k, (a, b) in enumerate(segs, 1):
            near = [h for h in hard if h["end"] > a - 2.5 and h["start"] < b + 2.5] if have_ref else []
            refs = []
            for h in near:
                if not refs or refs[-1] != h["text"]:
                    refs.append(h["text"])
            ref = "／".join(refs)
            txt = asr(wav[int(a * sr):int(b * sr)], ref, radical)
            if (not txt or not CJK.search(txt)):
                # 换宽一点的窗口、去掉参照再试一次（喊叫/音乐段容易空）
                aa, bb = max(0.0, a - 0.4), min(len(wav) / sr, b + 0.4)
                txt = asr(wav[int(aa * sr):int(bb * sr)], "", radical)
            rows.append({"start": round(a, 2), "end": round(b, 2), "text": txt, "ref": ref,
                         "ref_cues": [[h["start"], h["end"], h["text"]] for h in near]})
            if k % 10 == 0 or k == len(segs):
                log(f"[{tag}] ASR {k}/{len(segs)}")
        json.dump(rows, open(asr_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 3) 校对
    if args.no_llm:
        for r in rows:
            if not r["text"] or not CJK.search(r["text"]):
                best, best_ov = "", 0.0
                for cs, ce, ct in r.get("ref_cues", []):
                    o = min(r["end"], ce) - max(r["start"], cs)
                    if o > best_ov:
                        best, best_ov = ct, o
                r["final"], r["src"] = (best if len(norm(best)) >= 4 else ""), "ref"
            else:
                r["final"], r["src"] = r["text"], "asr"
    else:
        log(f"[{tag}] 模型校对 {len(rows)} 段…")
        for k, r in enumerate(rows, 1):
            if not r["text"] or not CJK.search(r["text"]):
                # ASR 没听到：如果画面有硬字幕，就用它翻成口语补上（标记 ref）
                best, best_ov = "", 0.0
                for cs, ce, ct in r.get("ref_cues", []):
                    if len(norm(ct)) < 4:
                        continue
                    o = min(r["end"], ce) - max(r["start"], cs)
                    if o > best_ov:
                        best, best_ov = ct, o
                if best:
                    cand = best if len(norm(best)) <= 8 else (translate_ref(best, llm) or best)
                    prev = next((x for x in reversed(rows[:k - 1]) if x.get("final")), None)
                    if prev and overlap(cand, prev["final"]) > 0.75:
                        r["final"], r["src"] = "", "dup"
                    else:
                        r["final"], r["src"] = cand, "ref"
                else:
                    r["final"], r["src"] = "", "asr"
                continue
            out, src = polish(r["text"], r.get("ref", ""), llm)
            ref = r.get("ref", "")
            if ref and len(norm(ref)) >= 4 and overlap(out, ref) < 0.18:
                # 听写跟字幕完全对不上：多半是听错了，改用参照译口语
                cand, best = "", -1.0
                for cs, ce, ct in r.get("ref_cues", []):
                    o = min(r["end"], ce) - max(r["start"], cs)     # 先看时间是否对得上
                    v = o * 10 + overlap(r["text"], ct)
                    if v > best:
                        cand, best = ct, v
                alt = translate_ref(cand, llm) if cand else ""
                if alt and overlap(alt, cand) >= 0.35:
                    out, src = alt, "ref2"
            r["final"], r["src"] = out, src
            if k % 10 == 0:
                log(f"[{tag}] 校对 {k}/{len(rows)}")

    # 4) 统一简繁 / 常见错字
    try:
        from opencc import OpenCC
        cc = OpenCC("t2s")
    except Exception:
        cc = None
    for r in rows:
        t = r["final"].strip()
        if cc:
            t = cc.convert(t)
        t = apply_fixes(t)
        r["final"] = t

    # 4.5) 被切在句中的碎句（以嘅/咗/哋开头）并回上一句
    merged = []
    for r in rows:
        t = r["final"].strip()
        if (merged and t and t[0] in "嘅咗哋" and r["start"] - merged[-1]["end"] < 0.6
                and len(merged[-1]["final"]) + len(t) <= 24):
            merged[-1]["final"] = merged[-1]["final"].rstrip() + t
            merged[-1]["end"] = r["end"]
            continue
        merged.append(r)
    rows = merged

    # 4.6) 上一句以连词收尾、下一句紧接着 → 并回同一句
    TAIL = ("因为", "所以", "但系", "但", "如果", "就", "都", "同", "而", "不过", "即系",
            "仲", "又", "先", "再", "或者", "唔单止", "好")
    joined = []
    for r in rows:
        t = r["final"].strip()
        if (joined and t and joined[-1]["final"].rstrip().endswith(TAIL)
                and r["start"] - joined[-1]["end"] < 0.5
                and len(joined[-1]["final"]) + len(t) <= 46):
            joined[-1]["final"] = joined[-1]["final"].rstrip() + t
            joined[-1]["end"] = r["end"]
            continue
        joined.append(r)
    rows = joined

    # 4.7) 存一份最终行，方便复查
    json.dump(rows, open(os.path.join(work, "final_rows.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # 5) 出字幕
    cues = to_cues([r for r in rows if r["final"]])
    srt = os.path.join(folder, base + ".srt")
    bdir = backup_old([srt,
                       os.path.join(folder, base + "_广拼版.srt"),
                       os.path.join(folder, base + "_广拼版.ass")])
    if bdir:
        log(f"[{tag}] 旧文件已备份到 {os.path.relpath(bdir, ROOT)}")
    write_srt(cues, srt)
    if args.pinyin:
        # 默认不出：注音要等 WorkBuddy agent 定稿后再做，避免草稿 ASS 混进交接物
        run([PY, os.path.join(ROOT, "add_pinyin.py"), srt, "--scheme", "gwping",
             "--pos", args.pos])

    # 6) 对照报告
    with open(os.path.join(work, "report.txt"), "w", encoding="utf-8") as f:
        f.write(f"{base}\n硬字幕 {len(hard)} 条 / 部首 {radical or '-'}\n\n")
        for r in rows:
            ov = round(overlap(r["final"], r.get("ref", "")), 2) if r.get("ref") else 0
            flag = "  <<< 可疑" if (r.get("ref") and ov < 0.3) else ""
            f.write(f"{r['start']:7.2f}-{r['end']:7.2f} [{r.get('src','')}] {r['final']}"
                    f"   || ref: {r.get('ref','')}{flag}\n")
    try:
        n_flag = sum(1 for r in rows if r.get("ref") and overlap(r["final"], r["ref"]) < 0.3)
        mark_pending(tag, base, len(cues), n_flag, not args.no_llm, video)
    except Exception as e:
        log(f"  （待办卡片写入失败：{e}）")
    log(f"[{tag}] 完成：{len(cues)} 条，用时 {time.time() - t0:.0f}s")
    return len(cues)


def main():
    ap = argparse.ArgumentParser(description="本地全自动粤语字幕 + 广拼注音")
    ap.add_argument("targets", nargs="*", help="集号（如 11）或视频路径；留空=全部")
    ap.add_argument("--force", action="store_true", help="已有成品也重做（含 OCR/ASR）")
    ap.add_argument("--regen", action="store_true", help="复用 OCR/ASR，只重做校对与字幕")
    ap.add_argument("--ollama", action="store_true", help="旧行为：启用本地 ollama 校对（默认关闭，校对交给 WorkBuddy agent）")
    ap.add_argument("--no-llm", action="store_true", help="兼容旧命令：强制不做本地模型校对（现在已是默认）")
    ap.add_argument("--pinyin", action="store_true", help="旧行为：定稿前额外出广拼版 srt/ass（默认不出）")
    ap.add_argument("--llm", default=os.environ.get("AUTO_SUB_LLM", "qwen3.5:9b"))
    ap.add_argument("--pos", default="top", choices=["top", "bottom"])
    ap.add_argument("--ocr-fps", type=float, default=1.2)
    ap.add_argument("--ocr-workers", type=int, default=3,
                    help="多集时并行 OCR 的线程数（OCR 只占 ~35%% GPU，可 2–3 路；默认 3，1=关）")
    ap.add_argument("--tag-prefix", default="",
                    help="集号前缀（如 史/初/高），多个片库都从 01 编号时避免互相覆盖缓存")
    args = ap.parse_args()

    # 支持：集号 / 单个 mp4 / 任意文件夹（扫里面的 mp4）
    jobs, sel = [], set()
    for t in args.targets:
        if os.path.isdir(t):
            for f in sorted(os.listdir(t)):
                if is_video(f):
                    jobs.append((args.tag_prefix + os.path.basename(f)[:2],
                                 os.path.join(t, f), os.path.abspath(t)))
        elif os.path.isfile(t) and is_video(os.path.basename(t)):
            jobs.append((args.tag_prefix + os.path.basename(t)[:2], os.path.abspath(t),
                         os.path.dirname(os.path.abspath(t))))
        else:
            sel.add(t)
    if not args.targets or sel:
        jobs += find_jobs(sel, args.force, args.regen, args.tag_prefix)
    jobs = list(dict.fromkeys(jobs))
    if not jobs:
        log("没有要处理的视频")
        return 0

    log(f"待处理 {len(jobs)} 个视频")

    # 0) 音画时长体检——必须最先做：片源错位时，硬字幕 OCR 和 ASR 时间戳都不可用
    bad = []
    for job in jobs:
        tag, video, _ = job
        ok, msg = av_check(video)
        if not ok:
            bad.append(tag)
            log(f"⛔ [{tag}] 片源音画不同步：{msg}")
            log(f"   已跳过，不改文件也不硬跑。请换成正常片源后再跑这一集。")
        else:
            log(f"[{tag}] 音画体检通过：{msg}")
    if bad:
        jobs = [j for j in jobs if j[0] not in bad]
        log(f"跳过 {len(bad)} 集（{'、'.join(bad)}），其余继续")
        if not jobs:
            log("没有可处理的视频，结束")
            return 1

    # 0.5) 并行 OCR 预跑（必须在加载 ASR 之前：ASR 吃显存，两者不能同时跑）
    pre_ocr_all(jobs, args)

    use_llm = args.ollama and not args.no_llm
    llm = Llm(args.llm) if use_llm else None
    if use_llm and not llm.ok:
        log("⚠️ 连不上 ollama，自动改为不做模型校对")
        llm, use_llm = None, False
    args.no_llm = not use_llm   # process() 里用它选草稿分支
    asr = Recognizer(ASR_MODEL)
    total = 0
    for job in jobs:
        try:
            total += process(job, args, asr, llm)
        except Exception as e:
            log(f"❌ {job[0]} 失败：{e}")
            import traceback
            traceback.print_exc()
    log(f"全部完成，共 {total} 条字幕")
    return 0


if __name__ == "__main__":
    sys.exit(main())
