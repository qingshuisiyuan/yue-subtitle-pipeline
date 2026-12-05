# AGENTS.md — 粤语字幕流水线 · AI Agent 工作区指令（模板）

> 本文件是给 AI 编码 agent（Claude Code / Trae / DSH / WorkBuddy 等）的**工作区常驻指令**。
> 开工时自动注入上下文；进度只认工作区落盘文件，不认会话记忆。
> 复制本模板到你的项目后，把「项目现状」一节填成你自己的。

## 0. 项目现状（按你的进度填写）

- 项目：粤语（广州话）字幕「四层注音」流水线。当前片源：`<片名>`（`<分辨率/编码>`，tag=`<tag>`）。
- 代码已通用化：换片源只在 `脚本/公共/src_config.py` 加映射，核心脚本不改。
- 入口统一 `脚本/粤字链/eprun.py <tag> <step>`；进度只认 `港剧工作区/<tag>/` 下的落盘文件。
- **文件树约定**：在用脚本全在 `脚本/`（公共 / 粤字链 / 粤字链/四阶段 / 中字链 / 老教育片），
  派工规范在 `规范/`，一次性脚本放 `归档/`。旧路径 `_work/tv/*.py`、根目录平铺的 `tv_*.py` 均已作废。

## 1. 文档导航（省 token：默认只读本文件）

开工默认不主动读任何 .md，只在遇到具体问题时按表按需查：

| 遇到什么 | 才读哪个 |
|---|---|
| 跑流水线 / 换片源 / 抽帧慢 / agent 派工 / GPU 互斥 | `流程手册.md`（唯一通用手册） |
| 源片是**粤语硬字幕**（港剧/电影，四层注音） | `SOP1_粤字转拼音.md`（画面粤字=唯一真值） |
| 源片是**普通话中字**（教育动画/粤音剧集，三行注音） | `SOP2_中字转拼音.md`（音频=真值，中字仅参照——**铁律与 SOP1 相反，先抽帧判断再选**） |
| 写定稿 fix*.py 的 agent 规范 | `规范/定稿规范_完整版.md` |
| 抄字 / zoom / 判稿 / SOP2 派工规范 | `规范/prompt_chaoshi_v2.md` · `prompt_zoom_v2.md` · `prompt_pangao_v2.md` · `prompt_zhongzi_agent.md` |
| 可视化流程 | `工作流程可视化.html` |

## 2. 铁律

- **粤字链：画面硬字幕 = 唯一文本真值 + 时间真值**。ASR 只补 OCR 读不出的虚词，永不覆盖画面实词。
  **中字链反过来：音频是真值**，画面中字只作参照（详见 SOP2）。
- **yue 字数 = 画面字数**；抄字账本里的 `?` 是「不确定标记」不是画面字符，yue 一律删半角 `?`，画面真有问号才用全角 `？`。
- **zh 必须人工翻译**，🚫 禁用外挂 SRT/机翻。每次覆盖前先备份。
- 命令纪律：绝不拼超长命令；统一用 `脚本/粤字链/eprun.py <tag> <step>`。
- **🚫 禁止按集复制脚本**：遇问题在通用脚本一处修源头，不要新建带集号的补丁。
- 🪙 Token 纪律：画面抄字全覆盖；判稿/交付零图片；**只读按批切的 `疑点_partN.md`，禁止读全量疑点清单**；
  zoom 只用 `select_zoom_v2.py` 的 `?` 优先清单、单行单图；并行 ≤4 agent/阶段、每个 ≥100 行。
- 🧹 **任务进行中禁止批量删除文件**（一次删 ≥50 个，如抽帧目录整目录删除）：中间产物一律保留在
  `港剧工作区/tmp/`，全部交付后收尾统一清理。只允许删单个状态文件（如 partial 断点文件）。

## 3. 环境

- **首次部署（0→1）**：运行 `python setup_env.py --yes`（自动 pip 装依赖、winget 装 ffmpeg、
  下载 Qwen3-ASR 到 `models/Qwen3-ASR-1.7B-hf`，国内默认走 hf-mirror 镜像）；
  然后 `python 脚本/公共/环境自检.py` 必须 ALL READY，有 FAIL 继续修到全过，才算配置完成。
- 用装好 torch/RapidOCR/ToJyutping/opencc/OpenCV 的 **系统 Python**，不要用工具自带 Python。
- Windows 控制台是 GBK 代码页：Python 调用前加 `$env:PYTHONIOENCODING='utf-8'`（eprun.py 内部已处理）。
- GPU 调度：OCR 与 ASR **绝不能同时跑**（ASR 吃满显存只能串行；OCR 集内引擎数可动态扩容，上限 6）。
  **互斥已自动化**：`脚本/公共/gpu_lock.py` 已装在 tv_ocr/tv_asr/tv_asr_win/auto_sub/tv_build/burn3，
  五重判据=锁+显存+进程+残留+利用率，另加开工前 8s 文件静默期，心跳停 180s 自动抢占；
  日志按天在 `港剧工作区/logs/gpu_lock-YYYYMMDD.log`，保留 7 天、单日 1MB 上限。
  **不要再手工写 `港剧工作区/GPU占用.md`**（自动生成，仅供人看）。
- 模型：Qwen3-ASR（环境变量 `QWEN_ASR_MODEL` 可覆盖，默认 `models/Qwen3-ASR-1.7B-hf`）；
  繁体 OCR `港剧工作区/models/cht_rec.onnx`。

## 4. 通用流程

详见 `流程手册.md`。换片源先在 `脚本/公共/src_config.py` 登记映射。

```bash
$PY 脚本/粤字链/tv_ocr.py <视频> --tag <tag> --workers 3   # 硬字幕 OCR
$PY 脚本/粤字链/eprun.py <tag> fuse               # OCR 融合 + ocr2yue
$PY 脚本/粤字链/eprun.py <tag> win                # 长段 ASR 补虚词
$PY 脚本/粤字链/eprun.py <tag> skip               # 片头/名单检测 → 抽帧确认 → 写 skip 区间
$PY 脚本/粤字链/eprun.py <tag> triage --skip <区间>   # ① 分诊拼图 → 抄字 agent
$PY 脚本/粤字链/eprun.py <tag> truth N            #   合并+三向比对+切疑点
# ② zoom agent 核对（脚本/粤字链/四阶段/zoom_full.py + 规范/prompt_zoom_v2.md）
# ③ 判稿 agent 写 fixN.py（规范/prompt_pangao_v2.md）
$PY 脚本/粤字链/eprun.py <tag> final              # ④ apply_fix→annotate→三道关→lint→ASS
$PY 脚本/粤字链/eprun.py <tag> build              # 压制两版 MP4
$PY 脚本/粤字链/eprun.py <tag> deliver            # 验收+交付
```

交付前 `脚本/粤字链/final_lint.py <tag>` 必须 ERROR 0、`脚本/粤字链/四阶段/check_truth.py <tag> --fix`
错音/字数 0。若报错先查是否真错误，回 fix 源头改；不要写 patch 脚本。

## 5. 派工纪律（多 agent 协作核心，实测踩坑固化）

**核心：派工 prompt 只传「差异上下文」，规范全文让 agent 自己读文件——不内联、不转述。**

标准派工 prompt（复制即用，把规范全文粘进来就是违纪）：

```
读 规范/prompt_chaoshi_v2.md 作为作业规范并严格遵守。
本批派工单：港剧工作区/<tag>/dispatch_0N.txt；输出 truth_partN.md。
本片人名/术语：<只列本片 5-10 个>。完毕汇报读图数 + 标 ? 行号。
```

zoom 换 `规范/prompt_zoom_v2.md` + zoom 行清单；判稿换 `规范/prompt_pangao_v2.md` + `judge_partN.txt` + `疑点_partN.md`；
SOP2 换 `规范/prompt_zhongzi_agent.md`。

**为什么**：主助手把规范全文写进 prompt = 生成 token（贵）+ agent 再读一遍（双份）；
只给路径 = 主助手写 3 行，agent 读文件一次。

铁律：

1. **≤4 个 agent/阶段**，每个 ≥100 行；一次派 10 个只会烧 token
2. **派完静默等通知，禁轮询/禁 sleep**——每次状态检查都是 token 往返
3. **停滞处置**：单次卡住给足 8–10 分钟（读大图慢正常）；**连续 2 次停滞 → 主助手直接接手做完，禁止第 3 次重派**
4. **>150 行批次**易停滞：派工前就拆细，或直接主助手做
5. **派工写明分批落盘**：每 2 图/50 行写一次，防中途卡住全丢
6. **纯文本转换/校对称重时主助手直接做**，比派 agent 协调更快
