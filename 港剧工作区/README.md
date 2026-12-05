# 港剧工作区 —— 流水线数据目录（本地数据，不入库）

流水线所有**中间产物与本地资源**都放在这里；`.gitignore` 已排除子目录，只保留本说明与全局易错字账本。

## 结构

| 路径 | 内容 | 谁生成 |
|---|---|---|
| `<tag>/` | 每个片源一个工作目录：`lines.json`（OCR cues）、`画面真值.md`（抄字账本）、`疑点清单.md`、`judge_*.txt`、`fix*.py`、`final.json`、`audit/`（拼图） | 流水线各步骤 |
| `models/cht_rec.onnx` | 繁体 OCR rec 权重（11MB，**已随仓库分发**；上游 PaddleOCR `chinese_cht_PP-OCRv3_rec`，Apache-2.0） | 已入库 |
| `quirks_global.json` | 全局易错字账本：`{"merged": {src: tgt}, "by_ep": {...}}`，triage/check_truth 读它做归一 | `mine_quirks.py` |
| `GPU占用.md` | GPU 占用状态（**自动生成，仅供人看，不要手工写**） | `脚本/公共/gpu_lock.py` |
| `logs/gpu_lock-YYYYMMDD.log` | GPU 锁日志（按天分文件，保留 7 天、单日 1MB 上限） | `gpu_lock.py` |
| `教育片/` | 老教育片管线数据：`进行中/<片库>/`（源片+SRT）、`成品/`（烧录 MP4）。可用 `YUE_EDU_ROOT` / `YUE_EDU_OUT` / `YUE_EDU_JINXING` 覆盖 | 老教育片脚本 |

## 说明

- **GPU 互斥已自动化**：OCR/ASR/压制入口都套了 `gpu_lock`（锁 + 显存 + 进程 + 残留 + 利用率五重判据，
  心跳防僵死）；查状态 `python 脚本/公共/gpu_lock.py`，应急跳过 `GPU_LOCK=0`。
- OCR（可 2–6 路动态扩容）与 ASR（吃满显存，串行）**绝不能同时跑**——锁会自动排队，不要人工干预。
- 疑点清单很大时，agent 只读按批切出的 `疑点_partN.md`，禁读全量。
- `<tag>/` 目录由流水线自动创建，删掉即重跑该片源。
