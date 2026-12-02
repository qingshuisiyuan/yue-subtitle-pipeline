# -*- coding: utf-8 -*-
"""One-shot environment check for the Cantonese subtitle pipeline. Run with system Python 3.10+."""
import os, shutil, sys, importlib

ROOT = os.path.dirname(os.path.abspath(__file__))
fail = []

def chk(name, fn):
    try:
        print("[OK]   %-18s %s" % (name, fn()))
    except Exception as e:
        print("[FAIL] %-18s %s: %s" % (name, type(e).__name__, e))
        fail.append(name)

chk("Python", lambda: sys.version.split()[0] + " | " + sys.executable)
chk("torch CUDA", lambda: (lambda t: (t.__version__, t.cuda.is_available(), t.cuda.get_device_name(0) if t.cuda.is_available() else "-"))(importlib.import_module("torch")))
chk("onnxruntime GPU", lambda: importlib.import_module("onnxruntime").get_available_providers())
chk("rapidocr", lambda: importlib.import_module("rapidocr_onnxruntime").RapidOCR.__name__)
chk("ToJyutping", lambda: importlib.import_module("ToJyutping").get_jyutping("yue"))
chk("opencc", lambda: importlib.import_module("opencc").OpenCC("t2s").convert("traditional"))
chk("cv2", lambda: importlib.import_module("cv2").__version__)
chk("PIL", lambda: importlib.import_module("PIL").__version__)
chk("transformers", lambda: importlib.import_module("transformers").__version__)
chk("ffmpeg", lambda: shutil.which("ffmpeg"))
chk("ffmpeg NVENC", lambda: "h264_nvenc" in os.popen("ffmpeg -hide_banner -encoders 2>nul").read())
chk("Qwen3ASR model", lambda: os.path.isdir(os.environ.get("QWEN_ASR_MODEL", "")) or "set QWEN_ASR_MODEL env var to local model dir")
chk("cht_rec model", lambda: os.path.isfile(os.path.join(ROOT, "港剧工作区", "models", "cht_rec.onnx")) or "put your traditional-Chinese OCR model at 港剧工作区/models/cht_rec.onnx")
print("\nRESULT:", "ALL READY" if not fail else "MISSING: " + ", ".join(fail))
sys.exit(1 if fail else 0)
