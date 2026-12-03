# ple-eval-gha

PLE（Physical-Engineering's Last Exam）dev 题 eval 的 GitHub Actions 承载仓库：
官方 kit + `ple-ds-scratch` 入口（DeepSeek 经自有 gate）+ 29 题分批 workflow。

- 迁移背景、建仓步骤、Secrets 配置、批次时长、结果回收：**[MIGRATION-GHA.md](MIGRATION-GHA.md)**
- 在网页创建 `.github/workflows/ple-eval.yml` 的步骤（唯一人工步骤）：**[WORKFLOW-TO-CREATE.md](WORKFLOW-TO-CREATE.md)**
- 本地自检计划：`python3 scripts/dry-run-plan.py`

数据集不进仓库：`kit/eval/run.py` 用 `HF_TOKEN`（GitHub Secret）在运行时从
Hugging Face 按需拉取。
