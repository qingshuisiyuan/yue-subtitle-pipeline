# 通用工具 + 效率纪律（开工唯一入口）

> 2026-11-29 通用化重构后，16 个按集复制脚本已归档至 `备份/20261129_091937_通用化重构/`。
> 所有片源/集数统一用 `eprun.py <tag> <step>`，参数只有 tag。
> 本文 = 原 README_通用工具.md + 效率与避坑清单.md 的合并版（减少必读文件数）。

## 0. 质量铁律与用户偏好（跨片源不变，最高优先级）

- **画面硬字幕是唯一文本真值（99.9%），ASR 不是**——绝不能用 ASR 覆盖画面字。
  ASR 只补 OCR 读不出的虚词；`yue` 字数必须 = 画面字数（少一字就少一拼音节，用户一眼看穿）。
- **定稿以「画面真值账本」为底**（`<tag>/画面真值.md`），不是 ASR 句子；抄字必须覆盖全部内容行。
- **zh 必须人工翻译**，禁用外挂 SRT/机翻——用户曾为此震怒。
- **交付前三道关全清零，助手自己看拼图核对**，不让用户逐条当质检员：
  `tv_check.py` 漏字闸门 + `audit_final.py` 读音核对 + `check_truth.py --fix` 画面闸门，再加 `final_lint.py`。
- 每片源交付**两版**（广拼/粤拼）分开；注释宁缺勿滥，密度每 3–4 句一处；
  实词用 key 染色、虚词/句式用 gloss 色卡；断句严格一行对一行（一条硬字幕 = 一条时间轴）。
- 看拼图抄字时**句末语气字族（㗎／喎／喋／啩／啫）多停留一眼**——缩小时最易看串，拿不准标 `?` 交 zoom。
  非对白段（片尾名单、画外演唱歌词）置 `("", "")` 但保留行号，角色当场念的对白不置空。

## A. 全流程命令

```bash
PY=python  # 用装好 torch/RapidOCR/ToJyutping 的 Python（Windows GBK 控制台需 $env:PYTHONIOENCODING='utf-8'）
PATH="/c/so/ffmpeg/bin:$PATH"
$PY _work/tv/eprun.py <tag> fuse       # OCR 融合 + ocr2yue
$PY _work/tv/eprun.py <tag> win        # 长段 ASR 补虚词（实时逐窗进度）
$PY _work/tv/eprun.py <tag> skip       # 片头名单检测
$PY _work/tv/eprun.py <tag> triage --skip <起>-<止>
# 抄字 agent 写 truth_part1..N.md（拼图阶段实时进度）
$PY _work/tv/eprun.py <tag> truth N    # 合并账本+三向比对+切疑点+判稿输入
# zoom agent 核对、判稿 agent 写 fix1..N.py
$PY _work/tv/eprun.py <tag> final      # apply_fix→annotate→三道关→lint→ASS
$PY _work/tv/eprun.py <tag> build      # 压制两版 MP4（ffmpeg -stats 实时进度）
$PY _work/tv/eprun.py <tag> deliver    # 验收+复制（抽帧逐张进度）
```

## B. 换片源只改配置，不改脚本

`src_config.py` 加 5 行映射（模板见《伦文叙》）：

```python
VIDEO_MAP  = {'新片': '<mkv 绝对路径>'}
SRCDIR_MAP = {'新片': '<源片夹（ASS 放这里）>'}
BAND_MAP   = {'新片': (930, 1040)}   # 硬字幕带绝对 y，人工量一次
SUBTOP_MAP = {'新片': 930}           # = band 顶
WH_MAP     = {'新片': (1920, 1080)}
CROP_MAP   = {'新片': 'crop=...'}
```

`hwaccel_args()` 对新增片源默认开 CUDA 硬解（AV1/HEVC 必需）。

## C. 三道关已内建 + 回归命令

- `tv_fuse.simp()` 保护粤字（喎/搵/撳），`apply_fix` 不再产禁用字
- `final_lint.py`/`triage.norm()` 的 PUNCT 含全角空格 U+3000 和 `-－`，空格/破折号宽窄不误报字数
- `check_truth.bases()` 的 `_STD_SIMPLIFY`（祇→只/辨→办/藉→借），简繁规范差异不误判错音

```bash
$PY final_lint.py <tag>                 # 必须 ERROR 0
$PY _work/tv/check_truth.py <tag> --fix # 错音/字数必须 0
```

仍报错即真错误，回 fix 源头改，**不要新建 `patch_final_<集>.py`**。

## D. 效率纪律（实测踩坑，保障质量前提下省时间/token）

### 抽帧：`-ss` 位置决定 1 秒 vs 7 分钟

| 场景 | `-ss` 位置 |
|---|---|
| 成品 MP4 验收（字幕已烧死） | `-i` **前**，实测 5550s 帧 1.1 秒，**无需硬解**（H.264） |
| 原片烧字幕预览（加载 ASS 滤镜） | `-i` **后**，否则字幕事件错位不显示 |

```bash
ffmpeg -y -v error -ss <秒> -i <成品.mp4> -frames:v 1 out.png          # 成品验收
ffmpeg -y -v error -hwaccel cuda -i <原片> -ss <秒> -vf "subtitles=x.ass" -frames:v 1 out.png  # 烧录预览
```

### triage 慢/CPU 低/GPU 不用 = 正常

`triage` = 分诊(1s) + 抽帧(8线程CUDA,帧缓存后秒过) + **PIL 拼图(38s, 单线程+磁盘IO)**。
拼图阶段 CPU 低、GPU 不用是正常的，不是卡死。已加进度 `[sweep] 拼图 N/190`。
首次 >3 分钟才查 `hwaccel_args(tag)` 是否为 `['-hwaccel','cuda']`。

### 长任务必须有进度（>5 秒就要让用户看到在动）

| 步骤 | 现在 |
|---|---|
| `win` ASR | `run(stream=True)` 逐窗转发 `N/总数` |
| `triage` 拼图 | 继承终端 + 每 20 张进度 |
| `build` 压制 | 继承终端 + ffmpeg `-stats` |
| `deliver`/`zoom_full` 抽帧 | 逐张/每 20 张进度 |

秒级文本校验（tv_check/audit_final）保持静默即可。长任务用后台跑，不要前台干等。

### agent 派工纪律（最大 token 黑洞，执行①已固化）

**核心：派工 prompt 只传「差异上下文」，规范全文让 agent 自己读文件——不内联、不转述。**

标准派工 prompt（复制即用，把规范全文粘进来就是违纪）：
```
读 _work/tv/prompt_chaoshi_v2.md 作为作业规范并严格遵守。
本批派工单：港剧工作区/<tag>/dispatch_0N.txt；输出 truth_partN.md。
本片人名/术语：<只列本片 5-10 个>。完毕汇报读图数 + 标 ? 行号。
```
zoom 换 `prompt_zoom_v2.md` + `zoom_plan.md`；判稿换 `prompt_pangao_v2.md` + `judge_partN.txt` + `疑点_partN.md`。
**为什么**：主助手把规范全文写进 prompt = 生成 token（贵）+ agent 再读一遍（双份）；只给路径 = 主助手写 3 行，agent 读文件一次。

铁律：
1. **≤4 个 agent/阶段**，每个 ≥100 行；一次派 10 个只会烧 token
2. **派完静默等通知，禁轮询/禁 sleep**——每次 TaskOutput 状态检查都是 token 往返，`sleep` 循环还会被 SIGTERM
3. **停滞处置**：单次卡住给足 8–10 分钟（lite 读大图慢正常）；**连续 2 次停滞 → 主助手直接接手做完，禁止第 3 次重派**（part9/fix10 教训：重派 = 整批 token 白烧）
4. **>150 行批次**易停滞：派工前就拆细，或直接主助手做
5. **派工写明分批落盘**：每 2 图/50 行写一次，防中途卡住全丢
6. **纯文本转换/校对称重时主助手直接做**，比派 agent 协调更快

### 其他

- **质量问题先分类再批量修**：final 闸门报错先看分类统计，同类一次脚本处理，别逐行试
- **诊断一次做全**：一条命令打印所有相关项（行数+键范围+禁用字+半角?），别挤牙膏
- **低级坑**：映射直接写字符本身别手写 Unicode 码位（㖞 是 0x359e 不是 0x54de）；复杂文件用 Write 别用 heredoc；fix*.py 布尔写 `False/True` 不写 `false/true`
