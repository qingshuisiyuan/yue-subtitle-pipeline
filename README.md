# yue-subtitle-pipeline · 粤语字幕四层注音流水线

把**带粤语硬字幕的影视片源**自动整理成四层注音字幕（粤字 + 罗马音 + 声调箭头 + 普通话译文），
并以 **AI 多智能体（agent）流水线**完成人工级校对，最终交付可烧录的 ASS 字幕与 MP4 成片。

![效果演示](docs/screenshot.png)

> 上图：交付成片的一帧。画面底部一层为画面粤字（唯一真值），其上一行为粤拼罗马音（含声调箭头），
> 画面顶部为普通话语译。字幕带位置、样式按片源在 `src_config.py` 配置。

## 四层注音是什么

每条字幕在原硬字幕（画面粤字）基础上叠加：

| 层 | 内容 | 说明 |
|---|---|---|
| ① 画面粤字 | 老闆，埋↘單↗！ | OCR 自画面硬字幕，**唯一文本真值**，字数与画面严格一致 |
| ② 罗马音 | lou5 baan2 maai4↗ daan1↗ | 粤拼（Jyutping）或广州话拼音方案，逐字对齐、声调箭头 |
| ③ 实词染色/虚词释义 | key 染色 + gloss 色卡 | 实词上色、虚词/句式给小注，宁缺勿滥（每 3–4 句一处） |
| ④ 普通话译文 | 老板，结↗账↗！ | **人工翻译**，禁机翻/禁外挂 SRT |

每部片交付**两版**：广拼版（广州话拼音方案）与粤拼版（Jyutping）。

## 流水线总览

```mermaid
flowchart LR
  A[片源 mkv/mp4] --> B[tv_ocr 硬字幕 OCR\n字幕带检测·多帧投票]
  A --> C[tv_asr_win 本地 ASR\nQwen3-ASR 只补虚词]
  B --> D[eprun fuse\nOCR 融合 + 初步粤拼]
  D --> E[eprun win\nASR 补虚词 + 证据包]
  E --> F[eprun triage\n分诊 + 抽帧拼图]
  F --> G["抄字 agent ×N\n照拼图写画面真值账本"]
  G --> H[eprun truth\n合并账本 + 三向比对\n切疑点 + 判稿输入]
  H --> I[zoom agent\n疑难字放大核对]
  I --> J["判稿 agent ×N\n写 fixN.py 修正"]
  J --> K[eprun final\napply_fix→annotate\n三道关→lint→ASS]
  K --> L[eprun build\ndeliver\n两版 MP4 + 验收]
```

**质量三道关**（交付前必须全部清零）：

1. `tv_check.py` 漏字闸门 —— yue 字数 = 画面字数，少一字就少一拼音节
2. `audit_final.py` 读音核对 —— 每个字的多音字读音逐个核对
3. `check_truth.py --fix` 画面闸门 —— 定稿与画面真值账本逐行比对
4. 外加 `final_lint.py` 总闸（ERROR 必须 0）

## 快速开始

### 1. 环境

Windows + NVIDIA GPU（实测 RTX 4060 可跑）+ ffmpeg（含 NVENC 更佳）。

```bash
pip install -r requirements.txt
# torch 请按 pytorch.org 官网命令安装匹配 CUDA 的版本
python 环境自检.py
```

### 2. 模型（不随仓库分发，自行准备）

| 模型 | 用途 | 放置位置 |
|---|---|---|
| [Qwen3-ASR-1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) | 本地粤语听写（只取字补虚词） | 本地目录，环境变量 `QWEN_ASR_MODEL` 指向 |
| 繁体 OCR rec 模型 | `cht_rec.onnx`（PaddleOCR `chinese_cht_PP-OCRv3_rec` ONNX 转换版） | **已随仓库分发** `港剧工作区/models/cht_rec.onnx` |

> `cht_rec.onnx` 上游为 PaddleOCR/RapidOCR，Apache-2.0 许可证，可再分发；
> 大模型（如 Qwen3-ASR，约 3GB）不入库，按上表自行下载。

### 3. 登记片源（只改配置，不改脚本）

在 `_work/tv/src_config.py` 加 5 行映射（视频路径 / 字幕带 y / 分辨率 / crop / 源片夹），
模板与示例见该文件注释。字幕带位置人工量一次即可。

### 4. 跑流水线

```bash
PY=python
# 本地听写（GPU 串行：OCR 与 ASR 不要同时跑）
$PY tv_ocr.py <视频.mp4> --tag <tag> --workers 3   # 硬字幕 OCR cue
$PY _work/tv/eprun.py <tag> fuse                   # OCR 融合 + 初步粤拼
$PY _work/tv/eprun.py <tag> win                    # ASR 补虚词（逐窗进度）
$PY _work/tv/eprun.py <tag> skip                   # 片头/名单检测 → 抽帧确认后写 skip 区间

# 四阶段 agent 作业（配套 prompt 见 _work/tv/prompt_*.md）
$PY _work/tv/eprun.py <tag> triage --skip <起>-<止>  # ① 分诊+拼图 → 抄字 agent 写 truth_partN.md
$PY _work/tv/eprun.py <tag> truth N                  #   合并账本+三向比对+切疑点
$PY _work/tv/zoom_full.py <tag> <行号...>            # ② zoom agent 核对疑难字 → apply_zoom
# ③ 判稿 agent 只读 judge_partN.txt + 疑点_partN.md，写 fixN.py
$PY _work/tv/eprun.py <tag> final                    # ④ 三道关+lint → ASS
$PY _work/tv/eprun.py <tag> build                    # 压制两版 MP4
$PY _work/tv/eprun.py <tag> deliver                  # 验收+交付
```

> 这套流程设计为**在人监督下由 AI 编码 agent（Claude Code / DSH / WorkBuddy 等）执行**：
> 抄字、zoom、判稿三类 agent 各有作业规范（`_work/tv/prompt_*.md`），
> 派工纪律与 token 节流见 [AGENTS.md](AGENTS.md) 与 [_work/tv/README.md](_work/tv/README.md)。

## 仓库结构

```
├── AGENTS.md                  # AI agent 工作区常驻指令（铁律 + 派工纪律，模板）
├── 环境自检.py                 # 一键环境自检
├── tv_ocr.py                  # 硬字幕 OCR（字幕带检测/多帧投票/繁体模型）
├── tv_fuse.py / ocr2yue.py    # OCR cue 融合 + 初步粤拼（含粤字保护的简繁归一）
├── asr_yue.py / tv_asr*.py    # Qwen3-ASR 本地听写（静音切分/逐窗进度）
├── annotate.py / add_pinyin.py# 粤拼注音 + 声调箭头（广拼/粤拼两版）
├── tv_ass.py / tv_build.py    # ASS 生成 / NVENC 压制
├── tv_check.py / audit_final.py / final_lint.py   # 质量闸门
├── apply_fix.py / revise.py / prep_evidence.py    # 修正回写 / ASR 融合 / 证据包
├── _work/tv/
│   ├── eprun.py               # 单一起点运行器：eprun.py <tag> <step>
│   ├── src_config.py          # 片源参数集中配置（换片源只改这里）
│   ├── triage / sweep_frames / merge_truth / check_truth / split_suspicion …
│   ├── zoom_full / select_zoom_v2 / apply_zoom    # zoom 流程
│   ├── deliver.py / mine_quirks.py                # 交付 / 易错字挖掘
│   ├── prompt_chaoshi_v2.md   # 抄字 agent 作业规范
│   ├── prompt_zoom_v2.md      # zoom agent 作业规范
│   ├── prompt_pangao_v2.md    # 判稿 agent 作业规范
│   └── README.md              # 命令手册 + 效率纪律（唯一通用手册）
├── docs/
│   ├── 四层字幕流程.md          # 完整 SOP（三道关原理 / 注释方案）
│   ├── 定稿规范.md             # 判稿 agent 写 fix*.py 的规范
│   ├── 工作流程可视化.html      # 浏览器打开的可视化流程图
│   └── screenshot.png
└── 港剧工作区/
    ├── quirks_global.json     # 全局易错字账本（mine_quirks.py 产出）
    └── models/                # cht_rec.onnx 繁体 OCR 权重（Apache-2.0，已入库）
```

## 文档

| 文档 | 内容 |
|---|---|
| [_work/tv/README.md](_work/tv/README.md) | 唯一通用手册：命令 + 配置 + 效率纪律（抽帧提速 / 进度输出 / agent 派工纪律） |
| [docs/四层字幕流程.md](docs/四层字幕流程.md) | 完整 SOP：注释方案、三道关原理、繁体 OCR 坑 |
| [docs/定稿规范.md](docs/定稿规范.md) | 判稿 agent 写 fix*.py 的格式与边界 |
| [docs/工作流程可视化.html](docs/工作流程可视化.html) | 浏览器打开的可视化流程板 |
| [AGENTS.md](AGENTS.md) | 给 AI 编码 agent 的工作区常驻指令模板 |

## 核心设计原则

- **画面硬字幕 = 唯一文本真值 + 时间真值**。ASR 只补 OCR 读不出的虚词，永不覆盖画面实词。
- **yue 字数 = 画面字数**：少一字就少一拼音节，用户一眼看穿。
- **zh 译文必须人工翻译**：禁用外挂 SRT / 机翻。
- **宁可漏注，不可错注**：注释密度每 3–4 句一处，拿不准就标 `?` 交 zoom 放大核对。
- **不按集复制脚本**：换片源只改 `src_config.py`，问题在通用脚本一处修源头。

## 声明

- 本仓库只包含**代码、文档与繁体 OCR 权重**（`cht_rec.onnx`，Apache-2.0），不含任何影视视频或字幕数据。
- 演示截图仅用于展示处理效果，画面版权归原片方所有。
- 请仅对**你拥有相应权利的片源**使用本流水线；仅供个人学习与研究。
