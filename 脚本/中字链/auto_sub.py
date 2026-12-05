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
  港剧工作区/final/NN.txt → txt2srt.py NN → add_pinyin.py "<集名>.srt" --scheme both → build_videos.py NN

用法：
  python auto_sub.py                 # 处理当前目录下所有含 mp4 的子文件夹（已有 srt 自动跳过）
  python auto_sub.py 11 12 13        # 只做这几集
  python auto_sub.py "D:/片子/a.mp4" # 单个视频（也支持 .mkv）
  python auto_sub.py --tag-prefix 史 "进行中/看動畫_學歷史_粵語_"  # 多片库并存时用前缀隔开编号
  python auto_sub.py --force 11      # 重做
  python auto_sub.py --pinyin 11     # 旧行为：额外出广拼版 srt/ass（默认不出）

产出（每集目录内）：
  <集名>.srt                汉字草稿（待 WorkBuddy agent 定稿）
  港剧工作区/<集号>/report.txt   逐条对照（ASR | 草稿 | 硬字幕参照），方便抽查

依赖（都已装好）：ffmpeg、torch+transformers、rapidocr_onnxruntime(GPU)、opencc、ToJyutping
"""
import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np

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
TMPROOT = os.path.join(ROOT, "港剧工作区", "tmp")   # 临时文件一律落在项目目录，收尾自动清理
os.makedirs(TMPROOT, exist_ok=True)
sys.path.insert(0, ROOT)
from check_av import describe as av_check  # noqa: E402  音画时长闸门（第一步）
ASR_MODEL = os.environ.get("QWEN_ASR_MODEL") or os.path.join(ROOT, "models", "Qwen3-ASR-1.7B-hf")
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

# 常见同音错字（可自行追加；按字面替换）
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


_OCR_TLS = threading.local()


def _ocr_engine():
    """每线程一个 RapidOCR 引擎（onnxruntime 会话线程内独占，互不干扰）。"""
    eng = getattr(_OCR_TLS, "eng", None)
    if eng is None:
        eng = Ocr()
        _OCR_TLS.eng = eng
    return eng


def _iter_frames(tmp, proc):
    """边抽边产：ffmpeg 写完一帧文件就立刻 yield (序号, 路径)，OCR 不空等抽帧。"""
    expect = 1
    while True:
        path = os.path.join(tmp, "f_%05d.jpg" % expect)
        if os.path.exists(path):
            yield expect - 1, path
            expect += 1
            continue
        if proc.poll() is not None:
            # ffmpeg 已退出：留 1s 缓冲等最后一帧落盘
            deadline = time.time() + 1.0
            while time.time() < deadline and not os.path.exists(path):
                time.sleep(0.05)
            if os.path.exists(path):
                continue
            return
        time.sleep(0.05)


def _gpu_stat():
    """nvidia-smi → (GPU利用率%, 显存已用MB, 显存总MB)；查询失败返回 None。"""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10).stdout.strip().splitlines()
        u, used, total = (int(x.strip()) for x in out[0].split(","))
        return u, used, total
    except Exception:
        return None


def _ocr_frames(proc, tmp, fps, top, bot, w, scale, auto, workers, partial_path=None):
    """消费抽帧队列：worker 池（每线程一个引擎）+ 动态扩容 tuner；返回按时间序 [(t, txt)]。

    断点续传（2026-12-04）：partial_path 指向 jsonl，每帧识别成功即追加落盘；
    重跑时先读入已完成帧（帧号→文本），这些帧不再入队识别，只补未完成帧。
    """
    q = queue.Queue()
    results, fails = {}, []
    done = threading.Event()
    spawn_lock = threading.Lock()
    save_lock = threading.Lock()
    save_f = None
    if partial_path:
        try:
            with open(partial_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    d = json.loads(line)
                    results[int(d["i"])] = (d["t"], d["txt"])
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"OCR 断点文件读取失败（忽略，从头识别）：{e}")
            results = {}
        if results:
            log(f"OCR 断点续传：已有 {len(results)} 帧识别结果，跳过重识")
        save_f = open(partial_path, "a", encoding="utf-8")

    def worker():
        eng = _ocr_engine()
        while True:
            try:
                item = q.get(timeout=0.5)
            except queue.Empty:
                if done.is_set():
                    return
                continue
            i, path = item
            t = round(i / fps, 2)
            txt = None
            for k in range(3):  # ffmpeg 落盘瞬间可能读到半截 jpg，重试兜底
                try:
                    txt = eng.frame(path, top, bot, w, scale)
                    break
                except Exception:
                    if k == 2 or not os.path.exists(path):
                        fails.append(i)
                        break
                    time.sleep(0.15)
            if txt:
                results[i] = (t, txt)
                if save_f:
                    with save_lock:
                        save_f.write(json.dumps({"i": i, "t": t, "txt": txt}, ensure_ascii=False) + "\n")
                        save_f.flush()

    thr = []

    def spawn():
        th = threading.Thread(target=worker, daemon=True)
        th.start()
        thr.append(th)

    for _ in range(workers):
        spawn()

    stop = threading.Event()
    if auto:
        def tuner():
            # 注意：done 只代表「抽帧流结束」，worker 通常还有几十秒积压要消化——
            # 扩容判断看队列积压，不看 done；tuner 存活到 worker 收工（stop 由主线程收尾时置位）
            while not stop.wait(10.0):   # 10s 采样一次：扩容慢一步只亏几秒，省 nvidia-smi 开销
                pending = q.qsize()
                if pending == 0 and done.is_set():
                    break                # 活真的干完了
                if len(thr) >= 6 or pending <= len(thr):
                    continue             # 没多少积压，不值得加引擎
                st = _gpu_stat()
                if st is None:
                    break                # 没有 nvidia-smi：保持当前引擎数不退化
                u, used, total = st
                if u < 85 and (total - used) > 1200:
                    with spawn_lock:
                        if len(thr) < 6:
                            spawn()
                            log(f"OCR 动态扩容：{len(thr)} 引擎（GPU {u}%，显存 {used}/{total}MB）")
        tuning = threading.Thread(target=tuner, daemon=True)
        tuning.start()

    try:
        try:
            for item in _iter_frames(tmp, proc):
                if item[0] in results:   # 断点已有该帧，跳过识别
                    continue
                q.put(item)
        finally:
            done.set()
        for t in list(thr):              # 等 worker 清空积压
            t.join()
        if auto:
            stop.set()                   # 收尾才让 tuner 退出
            tuning.join(timeout=12)
        with spawn_lock:         # 等 tuner 在途的 spawn 结束，线程列表才定形
            pass
        if fails:
            log(f"OCR 警告：{len(fails)} 帧识别失败已跳过（如第 {min(fails)} 帧）")
        if proc.returncode not in (0, None):
            raise RuntimeError(f"ffmpeg 抽帧失败（退出码 {proc.returncode}）")
        return [results[i] for i in sorted(results)]
    except Exception:
        proc.terminate()         # 中途出错别留孤儿 ffmpeg 占着临时目录
        raise
    finally:
        if save_f:
            try:
                save_f.close()
            except Exception:
                pass


def ocr_video(video, fps=1.2, workers=None, partial_path=None):
    """返回 [(start,end,text)]；没有硬字幕就返回空列表。

    抽帧与 OCR 流水并行（ffmpeg 边写帧边消费），引擎数自适应（2026-12-03）：
    - 动态扩容（默认）：起步 2 引擎，tuner 每 10s 采样 nvidia-smi，
      GPU 利用率 <85% 且显存余量 >1.2GB → 加 1 引擎，上限 6——
      利用率接近跑满即停（不追求 100%），显存余量始终 >1.2GB 防爆
      （OCR 阶段独享整卡，6×0.5GB 引擎 + 桌面 ~1.5GB，8GB 卡余量充足）。
    - 静态锁定：显式传 workers 或设环境变量 OCR_WORKERS=N（上限 3）；
      多集并跑（如有）每集固定 1 路，防止「集数×引擎」相乘爆显存。
    """
    w, h = probe_size(video)
    # 老片硬字幕在 78%–95%；「讀名篇」这批字幕贴得更低（约 88%–96%），
    # 95% 会把字底切掉导致 RapidOCR 整行丢弃，因此统一放宽到 98%。
    top, bot = int(h * 0.78), int(h * 0.98)      # 720p → 562..706
    scale = 2560.0 / w

    env = os.environ.get("OCR_WORKERS", "").strip()
    if workers is None and env.isdigit() and int(env) >= 1:
        workers = int(env)
    auto = workers is None
    workers = 2 if auto else max(1, min(3, int(workers)))

    cues = []
    # 2026-12-04 用户定稿：跑批过程中不做批量删除（沙箱拦截 >50 文件的删除会导致进程退出），
    # 临时目录保留，由主助手在任务收尾统一清理 港剧工作区/tmp/。
    tmp = tempfile.mkdtemp(dir=TMPROOT)
    log(f"[tmp] OCR 抽帧目录 {tmp}（收尾统一清理）")
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", f"fps={fps}",
         "-q:v", "2", os.path.join(tmp, "f_%05d.jpg")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rows = _ocr_frames(proc, tmp, fps, top, bot, w, scale, auto, workers, partial_path=partial_path)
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


class LazyAsr:
    """ASR 懒加载：首次真正调用才进显存。

    OCR 与 ASR 各自独占整卡（2026-12-03 用户定稿）：流程先 OCR 后 ASR，
    OCR 阶段显存里没有 ASR 权重（~3.4GB），引擎可以放心扩容。
    """

    def __init__(self):
        self._impl = None

    def __call__(self, *a, **kw):
        if self._impl is None:
            self._impl = Recognizer(ASR_MODEL)
        return self._impl(*a, **kw)


def norm(s):
    if _CC:
        s = _CC.convert(s)          # 硬字幕是繁体、听写是简体，先统一再比
    return re.sub(r"[\s\u3000~～·、，。！？!?\-—…「」『』“”\"'（）()：:；;]", "", s)


def overlap(a, b):
    A = set(norm(a))
    return len(A & set(norm(b))) / len(A) if A else 0.0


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


def mark_pending(tag, base, n_cues, n_flagged, video_file=None):
    """跑完一集留个待办卡片：下次会话里助手（或自动化）照着它接手校对。"""
    os.makedirs(PENDING, exist_ok=True)
    p = os.path.join(PENDING, f"{tag}.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write(f"# {tag} 待校对\n\n")
        f.write(f"- 视频：{os.path.basename(video_file) if video_file else base + '.mp4'}\n")
        f.write(f"- 现有字幕：{n_cues} 条（纯 ASR 草稿，校对交给 WorkBuddy agent）\n")
        f.write(f"- 可疑行：{n_flagged} 条\n")
        f.write(f"- 对照表：港剧工作区/{tag}/report.txt\n")
        f.write(f"- 定稿写到：港剧工作区/final/{tag}.txt（每行 `起 止 文本`）\n")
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
    再加载 ASR 模型逐集听写。这里只是填充 港剧工作区/NN/hard.json，process() 会直接复用。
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
        # 集间已经 n 路并行（每路一个引擎），集内 OCR 固定单路，防止引擎数相乘爆显存
        partial_p = os.path.join(WORK, tag, "ocr_partial.jsonl")
        hard = ocr_video(video, args.ocr_fps, workers=1, partial_path=partial_p)
        json.dump(hard, open(hard_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if os.path.exists(partial_p):
            os.remove(partial_p)     # 单文件删除，不触发批量拦截
        FRESH_OCR.add(tag)
        log(f"[{tag}] OCR 完成 {len(hard)} 条，{time.time() - t:.0f}s")

    with ThreadPoolExecutor(max_workers=n) as ex:
        futs = {ex.submit(one, it): it[0] for it in todo}
        for fu in as_completed(futs):
            try:
                fu.result()
            except Exception as e:
                log(f"[{futs[fu]}] OCR 预跑失败（留给单集重试）：{e}")


def process(job, args, asr):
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
        partial_p = os.path.join(work, "ocr_partial.jsonl")
        hard = ocr_video(video, partial_path=partial_p)
        json.dump(hard, open(hard_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if os.path.exists(partial_p):
            os.remove(partial_p)     # 单文件删除，不触发批量拦截；断点使命完成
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
        tmp = tempfile.mkdtemp(dir=TMPROOT)  # 收尾统一清理，不在跑批中删除
        log(f"[tmp] ASR 音频目录 {tmp}（收尾统一清理）")
        wp = os.path.join(tmp, "a.wav")
        extract_wav(video, wp)
        wav, sr = read_wav(wp)
        segs = split_on_silence(wav, sr)
        rows = []
        # 断点续传（2026-12-04）：每段听写完即追加 asr_partial.jsonl，
        # 中断重跑按段号跳过已完成段（split_on_silence 确定性，段号稳定）
        asr_partial = os.path.join(work, "asr_partial.jsonl")
        done_segs = {}
        try:
            with open(asr_partial, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        d = json.loads(line)
                        done_segs[int(d["k"])] = d["row"]
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"ASR 断点文件读取失败（忽略，从头听写）：{e}")
            done_segs = {}
        if done_segs:
            log(f"[{tag}] ASR 断点续传：已有 {len(done_segs)}/{len(segs)} 段，跳过已完成")
        save_f = open(asr_partial, "a", encoding="utf-8")
        for k, (a, b) in enumerate(segs, 1):
            if k in done_segs:
                rows.append(done_segs[k])
                continue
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
            save_f.write(json.dumps({"k": k, "row": rows[-1]}, ensure_ascii=False) + "\n")
            save_f.flush()
            if k % 10 == 0 or k == len(segs):
                log(f"[{tag}] ASR {k}/{len(segs)}")
        save_f.close()
        json.dump(rows, open(asr_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if os.path.exists(asr_partial):
            os.remove(asr_partial)   # 单文件删除，不触发批量拦截；断点使命完成

    # 3) 草稿整理（本地无 LLM：逐句定稿交给 WorkBuddy agent，见 SOP2 质量阶梯）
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
        run([PY, os.path.join(ROOT, "脚本", "老教育片", "add_pinyin.py"), srt, "--scheme", "gwping",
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
        mark_pending(tag, base, len(cues), n_flag, video)
    except Exception as e:
        log(f"  （待办卡片写入失败：{e}）")
    log(f"[{tag}] 完成：{len(cues)} 条，用时 {time.time() - t0:.0f}s")
    return len(cues)


def main():
    ap = argparse.ArgumentParser(description="本地全自动粤语字幕 + 广拼注音")
    ap.add_argument("targets", nargs="*", help="集号（如 11）或视频路径；留空=全部")
    ap.add_argument("--force", action="store_true", help="已有成品也重做（含 OCR/ASR）")
    ap.add_argument("--regen", action="store_true", help="复用 OCR/ASR，只重做校对与字幕")
    ap.add_argument("--pinyin", action="store_true", help="旧行为：定稿前额外出广拼版 srt/ass（默认不出）")
    ap.add_argument("--pos", default="top", choices=["top", "bottom"])
    ap.add_argument("--ocr-fps", type=float, default=1.2)
    ap.add_argument("--ocr-workers", type=int, default=3,
                    help="多集时并行 OCR 的线程数（OCR 只占 ~35%% GPU，可 2–3 路；默认 3，1=关）")
    ap.add_argument("--tag-prefix", default="",
                    help="集号前缀（如 史/初/高），多个片库都从 01 编号时避免互相覆盖缓存")
    ap.add_argument("--tag", default=None,
                    help="显式指定缓存 tag（默认 tag-prefix+文件名前2字符；集号>99 的片名如 138_/139_ 前2字符相同，必须显式指定）")
    args = ap.parse_args()

    # 支持：集号 / 单个 mp4 / 任意文件夹（扫里面的 mp4）
    def _tag(fn):
        return args.tag or (args.tag_prefix + os.path.basename(fn)[:2])

    jobs, sel = [], set()
    for t in args.targets:
        if os.path.isdir(t):
            for f in sorted(os.listdir(t)):
                if is_video(f):
                    jobs.append((_tag(f), os.path.join(t, f), os.path.abspath(t)))
        elif os.path.isfile(t) and is_video(os.path.basename(t)):
            jobs.append((_tag(t), os.path.abspath(t),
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

    # 0.5) 并行 OCR 预跑（必须在加载 ASR 之前：OCR 与 ASR 不能同时跑）
    pre_ocr_all(jobs, args)

    asr = LazyAsr()             # 懒加载：每集 process() 里 OCR 完才真正进显存（OCR 独享整卡）
    total = 0
    for job in jobs:
        try:
            total += process(job, args, asr)
        except Exception as e:
            log(f"❌ {job[0]} 失败：{e}")
            import traceback
            traceback.print_exc()
    log(f"全部完成，共 {total} 条字幕")
    return 0


if __name__ == "__main__":
    from gpu_lock import gpu_lock, GpuBusyTimeout
    _tag = next((os.path.basename(a) for a in sys.argv[1:] if not a.startswith("-")), "")
    try:
        with gpu_lock(_tag, need_mb=5500, note="中字链OCR+ASR"):
            sys.exit(main())
    except GpuBusyTimeout as e:
        print(f"[gpu_lock] {e}", file=sys.stderr)
        sys.exit(3)
