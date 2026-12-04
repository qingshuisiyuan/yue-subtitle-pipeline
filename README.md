# yue-subtitle-pipeline · 粤语字幕四层注音流水线

把**带硬字幕的粤语影视**自动整理成四层注音字幕（粤字 + 粤拼/广拼 + 词语口语解释 + 普通话翻译），
并以 **AI 多智能体（agent）流水线**完成人工级校对，最终交付可烧录的 ASS 字幕与 MP4 成片。

## 效果演示：两种成品版式

### 版式一 · 粤字原位（港剧/电影，源片自带粤语硬字幕）

| 粤拼版（Jyutping） | 广拼版（广州话拼音方案） |
|---|---|
| ![粤拼版](docs/screenshot.png) | ![广拼版](docs/screenshot_guangpin.png) |

四层结构（自下而上）：

| 层 | 内容 | 说明 |
|---|---|---|
| ① 画面粤字 | 我話你都打橫嚟講嘅！ | **原硬字幕原位保留，唯一文本真值**；yue 字数与画面严格一致 |
| ② 拼音 | ngo5 waa6 nei5 dou1 da2 waang4 lei4 gong2 ge3 | 逐字对齐声调；**拼音有两种**：粤拼（Jyutping）与广拼（广州话拼音方案），分两版交付 |
| ③ 词语口语解释 | 悬浮注释卡「打横嚟讲 da2 wang4 lei4 gong2 ＝胡搅蛮缠、蛮不讲理（字面『横着来讲』）」 | 每 3–4 句一处，宁缺勿滥 |
| ④ 普通话翻译 | 我说你这是胡搅蛮缠！ | 顶部白字，**人工翻译**，禁机翻/禁外挂 SRT |

### 版式二 · 普通话源片（教育动画等，源片自带普通话硬字幕）

![版式二](docs/screenshot_mandarin.png)

源片的普通话硬字幕**保留在底层原位**；流水线把「**粤字 + 拼音**」加到**最上层**——
底部普通话、顶部粤语粤字+粤拼，上下对照，适合教学场景。

## 用法：交给 agent 一键开工

本流水线设计为**由 AI 编码 agent 执行**（Trae / Claude Code / DSH / WorkBuddy 等均可）：
抄字、zoom 核对、判稿三类作业由多个 agent 各按规范文件并行完成，人只负责看拼图定稿与验收。

**三步开工：**

**1. 克隆仓库，用 agent 平台打开仓库目录**

```bash
git clone https://github.com/qingshuisiyuan/yue-subtitle-pipeline.git
cd yue-subtitle-pipeline
```

**2. 第一句话：让 agent 配好仓库、环境、模型**（复制即用）

```text
读 AGENTS.md 并严格遵守。运行 python setup_env.py --yes 把本仓库配置到可用：
缺依赖就 pip 装、没有 ffmpeg 就装、ASR 模型下载到 models/（约 3GB，国内走 hf-mirror 镜像），
最后跑 python 环境自检.py，把 ALL READY 清单给我看，有 FAIL 就继续修到全过。
```

**3. 第二句话：指定视频立刻开工**（agent 自动判断字幕类型、选对 SOP）

```text
片源：<视频路径>，tag：<名字>。抽帧判断源片硬字幕类型，按对应 SOP 做完并交付：
粤语粤字源片 → docs/SOP1_粤字转拼音.md；普通话中字源片 → docs/SOP2_中字转拼音.md。
交付广拼/粤拼两版 ASS+MP4，质量闸门全清零才算完成。
```

**4. agent 接管后的协作纪律**（已固化在 [AGENTS.md](AGENTS.md)，agent 会自动遵守）：

- 抄字 agent 读 `prompt_chaoshi_v2.md`、zoom agent 读 `prompt_zoom_v2.md`、判稿 agent 读 `prompt_pangao_v2.md`
- ≤4 agent/阶段、只传规范文件路径不内联全文、派完静默等通知
- 交付前三道质量闸门（漏字/读音/画面真值）+ final_lint 必须全部清零

> 模型：繁体 OCR `cht_rec.onnx`（Apache-2.0）已随仓库附带；Qwen3-ASR 由 `setup_env.py --yes`
> 自动下载到 `models/Qwen3-ASR-1.7B-hf`（约 3GB，国内默认走 hf-mirror 镜像），也可手动放置。
> 不用 agent 也可以手动逐步：`python setup_env.py --yes` → 直接看下面「手动逐步执行」。

## 流水线总览

```mermaid
flowchart TB
  subgraph S1["① 本地听写（GPU 串行：OCR 与 ASR 绝不同时跑）"]
    direction LR
    A[片源<br>mkv/mp4] --> B[tv_ocr<br>硬字幕 OCR] --> C[eprun fuse<br>OCR 融合+粤拼] --> D[eprun win<br>ASR 补虚词]
  end
  subgraph S2["② Agent 四阶段定稿（多智能体并行）"]
    direction LR
    E[eprun triage<br>分诊+拼图] --> F["抄字 agent ×N<br>画面真值账本"] --> G["zoom agent<br>疑难字放大核对"] --> H["判稿 agent ×N<br>写 fixN.py"]
  end
  subgraph S3["③ 质检交付（三道关清零才交付）"]
    direction LR
    I[eprun final<br>三道关+lint→ASS] --> J[eprun build<br>两版 MP4] --> K[eprun deliver<br>验收交付]
  end
  D --> E
  H --> I
```

**质量三道关**（交付前必须全部清零）：

1. `tv_check.py` 漏字闸门 —— yue 字数 = 画面字数，少一字就少一拼音节
2. `audit_final.py` 读音核对 —— 每个字的多音字读音逐个核对
3. `check_truth.py --fix` 画面闸门 —— 定稿与画面真值账本逐行比对
4. 外加 `final_lint.py` 总闸（ERROR 必须 0）

## 手动逐步执行（不想用 agent 也可以）

```bash
PY=python
# 本地听写（GPU 串行：OCR 与 ASR 不要同时跑）
$PY tv_ocr.py <视频.mp4> --tag <tag> --workers 3   # 硬字幕 OCR cue
$PY _work/tv/eprun.py <tag> fuse                   # OCR 融合 + 初步粤拼
$PY _work/tv/eprun.py <tag> win                    # ASR 补虚词（逐窗进度）
$PY _work/tv/eprun.py <tag> skip                   # 片头/名单检测 → 写 skip 区间
$PY _work/tv/eprun.py <tag> triage --skip <起>-<止>  # 分诊+拼图
$PY _work/tv/eprun.py <tag> truth N                # 合并账本+三向比对+切疑点
$PY _work/tv/zoom_full.py <tag> <行号...>          # 疑难字放大核对 → apply_zoom
# 判稿：手工或 agent 写 fixN.py（格式见 docs/定稿规范.md）
$PY _work/tv/eprun.py <tag> final                  # 三道关+lint → ASS
$PY _work/tv/eprun.py <tag> build                  # 压制两版 MP4
$PY _work/tv/eprun.py <tag> deliver                # 验收+交付
```

片源登记：在 `_work/tv/src_config.py` 加 5 行映射（视频路径 / 字幕带 y / 分辨率 / crop / 源片夹），
换片源只改配置、不改脚本。

## 仓库结构

```
├── AGENTS.md                  # AI agent 工作区常驻指令（铁律 + 派工纪律，模板）
├── setup_env.py               # 一键配置：依赖/ffmpeg/ASR 模型 + 环境自检
├── 环境自检.py                 # 一键环境自检
├── auto_sub.py / check_av.py  # SOP2 听写管线：草稿 SRT + 画面中字参照 / 音画体检闸门
├── suspicious_wins.py / merge_fix.py  # SOP2 可疑行细听窗口清单 / 合并定稿批 fix_partN.py
├── txt2srt.py / build_videos.py   # SOP2 定稿行→SRT / NVENC 烧录
├── ass3.py / burn3.py         # SOP2 方案C 三行注音：装配（拼音/粤字贴顶+解释贴中字上）/ 烧录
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
│   ├── split_zhongzi.py       # SOP2 切批助手（SRT/report/asr_win 按批切片）
│   ├── merge_gloss.py         # SOP2 合并 gloss_partN.json 并校验命中定稿
│   ├── zoom_full / select_zoom_v2 / apply_zoom    # zoom 流程
│   ├── deliver.py / mine_quirks.py                # 交付 / 易错字挖掘
│   ├── prompt_chaoshi_v2.md   # 抄字 agent 作业规范
│   ├── prompt_zoom_v2.md      # zoom agent 作业规范
│   ├── prompt_pangao_v2.md    # 判稿 agent 作业规范
│   └── README.md              # 命令手册 + 效率纪律（唯一通用手册）
├── docs/
│   ├── SOP1_粤字转拼音.md      # 完整 SOP1（三道关原理 / 注释方案）
│   ├── 定稿规范.md             # 判稿 agent 写 fix*.py 的规范
│   ├── 工作流程可视化.html      # 浏览器打开的可视化流程板
│   ├── screenshot.png          # 版式一·粤拼版演示
│   ├── screenshot_guangpin.png # 版式一·广拼版演示
│   └── screenshot_mandarin.png # 版式二·普通话源片演示
└── 港剧工作区/
    ├── quirks_global.json     # 全局易错字账本（mine_quirks.py 产出）
    └── models/                # cht_rec.onnx 繁体 OCR 权重（Apache-2.0，已入库）
```

## 文档

| 文档 | 内容 |
|---|---|
| [docs/SOP1_粤字转拼音.md](docs/SOP1_粤字转拼音.md) | **SOP1**：源片自带粤语硬字幕（港剧/电影）。画面粤字 = 唯一文本真值，OCR+ASR 融合 + 三道关 |
| [docs/SOP2_中字转拼音.md](docs/SOP2_中字转拼音.md) | **SOP2**：源片自带普通话中字（教育动画/粤音剧集）。音频 = 真值、画面中字仅参照；agent 定稿 + L3 交叉抽验 + 三行注音（方案C） |
| [_work/tv/README.md](_work/tv/README.md) | 唯一通用手册：命令 + 配置 + 效率纪律（抽帧提速 / 进度输出 / agent 派工纪律） |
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
