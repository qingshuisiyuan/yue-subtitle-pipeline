# 港剧工作区 —— 流水线数据目录（本地数据，不入库）

流水线所有**中间产物与本地资源**都放在这里；`.gitignore` 已排除子目录，只保留本说明与全局易错字账本。

## 结构

| 路径 | 内容 | 谁生成 |
|---|---|---|
| `<tag>/` | 每个片源一个工作目录：`lines.json`（OCR cues）、`画面真值.md`（抄字账本）、`疑点清单.md`、`judge_*.txt`、`fix*.py`、`final.json`、`audit/`（拼图） | 流水线各步骤 |
| `models/cht_rec.onnx` | 繁体 OCR rec 权重（11MB，**已随仓库分发**；上游 PaddleOCR `chinese_cht_PP-OCRv3_rec`，Apache-2.0） | 已入库 |
| `quirks_global.json` | 全局易错字账本：`{"merged": {src: tgt}, "by_ep": {...}}`，triage/check_truth 读它做归一 | `mine_quirks.py` |
| `GPU占用.md` | 多工具协作时的 GPU 占用锁（可选） | 人工维护 |

## 说明

- OCR（可 2–3 路并行）与 ASR（吃满显存，串行）**绝不能同时跑**。
- 疑点清单很大时，agent 只读按批切出的 `疑点_partN.md`，禁读全量。
- `<tag>/` 目录由流水线自动创建，删掉即重跑该片源。
