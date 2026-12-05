# -*- coding: utf-8 -*-
"""One-shot environment check. 用系统 Python 3.10+ 运行：python 脚本/公共/环境自检.py"""
import os, shutil, sys, importlib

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

# ASR 模型：环境变量优先；否则用 setup_env.py 下载到仓库 models/ 的本地目录
ASR_MODEL = os.environ.get("QWEN_ASR_MODEL") or os.path.join(ROOT, "models", "Qwen3-ASR-1.7B-hf")
fail = []


def chk(name, fn):
    try:
        print("[OK]   %-18s %s" % (name, fn()))
    except Exception as e:
        print("[FAIL] %-18s %s: %s" % (name, type(e).__name__, e))
        fail.append(name)


def project_layout():
    need = ['脚本/公共', '脚本/粤字链', '脚本/粤字链/四阶段', '脚本/中字链', '脚本/老教育片',
            '规范', '港剧工作区/models']
    miss = [n for n in need if not os.path.exists(os.path.join(ROOT, n))]
    if miss:
        raise FileNotFoundError('缺目录: ' + ', '.join(miss))
    return f'{len(need)} 个目录齐备'


def video_sources():
    """片源登记表体检：源片可能已清理，只报告不判 FAIL。"""
    import src_config as CFG
    tags = list(CFG.VIDEO_MAP)
    out = []
    for t in tags:
        p = CFG.video_for(t)
        out.append(f'{t}={"有" if p and os.path.exists(p) else "无"}')
    print('[INFO] %-18s %s' % ('video sources', ' '.join(out) or '（未登记单片，按需在 src_config.py 添加）'))
    roots = f'VIDEO_ROOT={CFG.VIDEO_ROOT}'
    if CFG.SERIES_ROOT:
        roots += f' SERIES_ROOT={CFG.SERIES_ROOT}'
    print('[INFO] %-18s %s' % ('source roots', roots))
    return '已登记 %d 个单片 tag' % len(tags)


chk("Python", lambda: sys.version.split()[0] + " | " + sys.executable)
chk("Python>=3.10", lambda: (_ for _ in ()).throw(RuntimeError('需 >=3.10，当前 ' + sys.version.split()[0]))
    if sys.version_info < (3, 10) else 'OK')
chk("project layout", project_layout)
chk("torch CUDA", lambda: (lambda t: (t.__version__, t.cuda.is_available(),
                                      t.cuda.get_device_name(0) if t.cuda.is_available() else '-'))(
    importlib.import_module("torch")))
chk("onnxruntime GPU", lambda: importlib.import_module("onnxruntime").get_available_providers())
chk("rapidocr", lambda: importlib.import_module("rapidocr_onnxruntime").RapidOCR.__name__)
chk("ToJyutping", lambda: importlib.import_module("ToJyutping").get_jyutping("yue"))
chk("opencc", lambda: importlib.import_module("opencc").OpenCC("t2s").convert("traditional"))
chk("cv2", lambda: importlib.import_module("cv2").__version__)
chk("PIL", lambda: importlib.import_module("PIL").__version__)
chk("transformers", lambda: importlib.import_module("transformers").__version__)
chk("ffmpeg", lambda: shutil.which("ffmpeg"))
chk("ffmpeg NVENC", lambda: "h264_nvenc" in os.popen("ffmpeg -hide_banner -encoders 2>nul").read())
chk("Qwen3ASR model", lambda: ASR_MODEL if os.path.isdir(ASR_MODEL)
    else (_ for _ in ()).throw(FileNotFoundError(ASR_MODEL + '（运行 python setup_env.py --yes 自动下载）')))
chk("cht_rec model", lambda: os.path.isfile(os.path.join(ROOT, '港剧工作区', 'models', 'cht_rec.onnx')))
chk("gpu_lock", lambda: __import__("gpu_lock").busy_reason(5500)[1])
chk("video sources", video_sources)
print("\nRESULT:", "ALL READY" if not fail else "MISSING: " + ", ".join(fail))
sys.exit(1 if fail else 0)
