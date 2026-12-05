# -*- coding: utf-8 -*-
"""一键配置仓库：依赖 / ffmpeg / ASR 模型 / 环境自检。

用法:
  python setup_env.py          # 只检查，打印缺什么
  python setup_env.py --yes    # 自动安装依赖、装 ffmpeg、下载 ASR 模型
"""
import os, sys, shutil, subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
YES = "--yes" in sys.argv
ASR_DIR = os.path.join(ROOT, "models", "Qwen3-ASR-1.7B-hf")
ASR_REPO = os.environ.get("ASR_HF_REPO", "Qwen/Qwen3-ASR-1.7B")
PIP_MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"  # pip 失败自动重试国内镜像

CORE_IMPORTS = ["numpy", "cv2", "PIL", "rapidocr_onnxruntime", "onnxruntime",
                "ToJyutping", "opencc", "transformers", "psutil"]

def head(msg):
    print(f"\n=== {msg} ===", flush=True)

def have(mod):
    try:
        __import__(mod)
        return True
    except ImportError:
        return False

def pip_install(args):
    print("$ pip install " + " ".join(args), flush=True)
    r = subprocess.run([PY, "-m", "pip", "install", "--no-input"] + args)
    if r.returncode:
        print("pip 失败，改用清华镜像重试 …", flush=True)
        subprocess.run([PY, "-m", "pip", "install", "--no-input", "-i", PIP_MIRROR] + args)
        return False
    return True

# 1) Python 版本
head("1/5 Python")
print(sys.version.split()[0], "|", sys.executable)
if sys.version_info < (3, 10):
    sys.exit("需要 Python >= 3.10")

# 2) pip 依赖
head("2/5 pip 依赖")
missing = [m for m in CORE_IMPORTS if not have(m)]
if not missing:
    print("OK：核心依赖齐全")
elif YES:
    if "torch" not in sys.modules and not have("torch"):
        print("提示：正在装 PyPI 默认 torch；NVIDIA 显卡用户建议之后换 CUDA 版（pytorch.org），速度差数倍", flush=True)
    pip_install(["-r", os.path.join(ROOT, "requirements.txt")])
else:
    print(f"缺少: {missing}\n→ 运行 python setup_env.py --yes 自动安装")

# 3) ffmpeg
head("3/5 ffmpeg")
if shutil.which("ffmpeg"):
    print("OK：", shutil.which("ffmpeg"))
elif YES:
    subprocess.run(["winget", "install", "--id", "Gyan.FFmpeg", "-e",
                    "--accept-source-agreements", "--accept-package-agreements"])
    print("已执行 winget 安装；若本会话仍找不到 ffmpeg，请重开终端再试")
else:
    print("缺失 → winget install --id Gyan.FFmpeg -e（或官网下载加入 PATH）")

# 4) Qwen3-ASR 模型（约 3GB）
head("4/5 Qwen3-ASR 模型")
if os.path.isdir(ASR_DIR):
    print("OK：", ASR_DIR)
elif YES:
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")  # 国内镜像；海外可设回官方
    print(f"下载 {ASR_REPO} → {ASR_DIR}\n（HF_ENDPOINT={os.environ['HF_ENDPOINT']}）", flush=True)
    try:
        from huggingface_hub import snapshot_download
        snapshot_download(ASR_REPO, local_dir=ASR_DIR)
        print("下载完成")
    except Exception as e:
        print(f"下载失败：{e}\n→ 可手动下载 {ASR_REPO} 放到 {ASR_DIR}，或重试本命令")
else:
    print(f"缺失 → python setup_env.py --yes 自动下载（约 3GB，走 hf-mirror 镜像）\n  或手动下载 {ASR_REPO} 放到 {ASR_DIR}")

# 5) 环境自检
head("5/5 环境自检")
subprocess.run([PY, os.path.join(ROOT, "脚本", "公共", "环境自检.py")])

print("\n=== 完成。下一步（在 agent 平台发送） ===")
print(f'片源：<视频路径>，tag：<名字>。按 流程手册.md 流程把它做成四层注音字幕，'
      f'字幕带自己抽帧量，交付广拼/粤拼两版 ASS+MP4，三道关+final_lint 清零。')
