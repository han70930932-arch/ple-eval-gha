# MIGRATION-GHA — PLE dev 题 eval 从 gege 迁到 GitHub Actions

交接说明。背景与现状先行，操作步骤在后。所有密钥只写名字和用途，不写值。

## 1. 为什么迁、迁什么

- gege（InstaBox 免费沙箱）这条路**永久关闭**：kit 的 `eval/run.py` 跑题时
  Harbor 必然拉起 gost egress sidecar（`eval/run.py::allowlisted()` 把 verifier
  硬编码为 allowlist 模式，无任何绕过开关，kit 又不许改），而 InstaBox 免费
  套餐禁代理、已正式发警告。不要再在 gege 上跑 Harbor eval。
- 冒烟 3 题都已跑过但成绩不作数，三题都要在新 host 重跑：
  - `wind-diaphragm-shear`、`data-center-site-model` 的 0 分源于 **VM 重启造成
    的 gate 502 窗口**（约 10:03–10:12 UTC，VM 重启把 gate 进程和
    ple-gate-tunnel unit 一起清掉），不是 harness 能力问题；eval 循环本身已在
    gege 端到端验证通（真实模型调用、真实产出文件、真实判分）。
  - `fire-test-validation-memo` 被 egress 事件中断（attempt1 毁于 502 窗口，
    attempt2 毁于停 gost）。
- 迁移目标：**GitHub Actions**（Kaggle 跑不了 Docker，排除）。GHA 无代理禁令，
  gost sidecar 在那边是 Harbor 的正常工作方式。runner 为 4 vCPU / ~15 GB RAM /
  145 GB 磁盘（本账号实测口径）。
- 模型链路不变：harness 仍经公网 gate 调 DeepSeek ——
  `https://gate.chuangda.abrdns.com:8443` → ECS Caddy → 反向 SSH 隧道 → VM
  gate:8091 → DeepSeek。judge 沿用冒烟口径 option 3（入口自身模型，即经 gate
  的 deepseek-chat；workflow 不设 `JUDGE_*` / `MODEL_PROXY_*`，run.py 自动回退）。

## 2. 仓库里有什么（本目录 `~/workspace/ple/gha-repo/`，共约 2 MB）

| 路径 | 内容 |
|---|---|
| `kit/` | 官方 kit 仓库的完整副本（与 `~/workspace/ple/kit` 逐文件一致，已 diff 验证），含 `eval/run.py`、`kit/` 包、`docs/`、示例提交。未改一字。 |
| `my-harness-ds/` | DeepSeek scratch 入口副本（与 `~/workspace/ple/my-harness-ds` 逐文件一致）。`submission.yaml` 里仍是 `https://api.deepseek.com/v1`，运行时由 workflow 的 `--model-base-url` 覆盖为 gate 地址，不改文件。 |
| `batches.json` | 29 题的批次划分（9 批），workflow 和 dry-run 脚本共用。 |
| `workflows-source/ple-eval.yml` | workflow 源文件（留档）。**Actions 只认 `.github/workflows/` 下的文件**，这份不会被执行。 |
| `WORKFLOW-TO-CREATE.md` | 在 GitHub 网页创建 `.github/workflows/ple-eval.yml` 的步骤 + 逐字相同的 YAML 全文。 |
| `scripts/dry-run-plan.py` | 本地自检：校验 batches 覆盖 29 题恰好一次，并打印每批将执行的完整命令。 |
| `.gitignore` | 挡 `*.env`、`kit/runs/`、`my-harness-ds/artifacts/`，防密钥和大文件误提交。 |

**数据集（956 MB）绝不进仓库。** `eval/run.py` 本来就支持用 `HF_TOKEN` 从
Hugging Face 拉取所需任务（按批按需下载到 runner 的 `~/.cache/plebench`，
并把数据集 commit 记录进 `results.json`），workflow 走的正是这条原生路径，
不需要额外下载步骤。

## 3. 建仓与推送（主 agent 做）

建议仓库名：`ple-eval-gha`（账号 `han70930932-arch`）。

⚠️ **公开/私有先定这一件事**：私有仓库免费额度是每月 2,000 分钟 Actions 时长，
本轮全跑一遍的估计总时长约 1,300–1,900 分钟（见 §6），加上补跑很容易超额；
公开仓库的 GitHub-hosted runner 分钟数免费。本仓库内容里没有任何密钥
（env 文件由 Secrets 在运行时生成，`.gitignore` 也挡了），且正式参赛交付物
本来就要求公开仓库 —— **建议建公开仓库**，最终由用户拍板。

```bash
# 在 gha-repo/ 里（主 agent 执行；建仓本身走 GitHub 网页或连接器，
# 因为 Muse 的 GitHub App 不能建仓）
git init -b main
git add .
git status            # 必须确认：没有 *.env、没有 dataset、没有 runs/
git commit -m "PLE dev eval on GitHub Actions: kit + ple-ds-scratch + batches"
git remote add origin https://github.com/han70930932-arch/ple-eval-gha.git
git push -u origin main
```

推送后剩下的唯一人工步骤：用户按 `WORKFLOW-TO-CREATE.md` 在网页创建
`.github/workflows/ple-eval.yml`（GitHub App 推不了 workflow 文件，403）。

## 4. Secrets（用户在仓库 Settings 里配，值不要进聊天/文档）

Settings → Secrets and variables → Actions → **Secrets** 标签：

| 名字 | 用途 | 值从哪来 |
|---|---|---|
| `PLE_GATE_KEY` | workflow 写进 `kit/local.env` 的 `MODEL_API_KEY`，harness 和 judge 经 gate 调 DeepSeek 都用它 | VM 上 `~/workspace/ple/gate.env` 里我们自设的 gate 钥（不是 DeepSeek 的 API key 本身；从该文件复制粘贴，不要经聊天中转） |
| `HF_TOKEN` | run.py 从 HF 拉取 gated 数据集 `google/physical-engineerings-last-exam` 的任务文件夹 | HF 账户 `han70930932` 的 **read** token（该账户已被授予数据集访问权）；在 huggingface.co → Settings → Access Tokens 生成 |

**Variables** 标签（可选，一般不用动）：

| 名字 | 用途 | 默认 |
|---|---|---|
| `PLE_GATE_BASE_URL` | 覆盖 gate 地址（gate 搬家时才改） | `https://gate.chuangda.abrdns.com:8443` |

## 5. workflow 怎么跑

Actions → “PLE dev-set eval (DeepSeek scratch harness)” → Run workflow：

- `only_batch` 留空：9 批**串行**全跑（matrix `max-parallel: 1`，因为共用一个
  gate 和一个 DeepSeek 账号；`concurrency` 还挡了两个 workflow 同时跑）。
- `only_batch` 填批次名：只跑该批，补跑失败/超时批次专用。
- 每个 eval job 的流程：gate 健康检查（在独立的 `gate-check` job 里先行，不过
  就整轮快速失败）→ 清磁盘 → 装 uv + Harbor 0.20.0 → 由 Secrets 生成
  `kit/local.env` → `uv run python eval/run.py ../my-harness-ds --env-file
  local.env --model-base-url <gate>/v1 --tasks <本批> --trials 1 --out
  runs/<批次>` → 上传结果 artifact（`if: always()`，eval 失败也上传）→ 若
  run.py 非零退出，最后一步把 job 标红并写明补跑方法。
- **gate 健康检查口径**：`GET <gate>/v1/models` 无 key 期望 **401**、带
  `PLE_GATE_KEY` 期望 **200**，重试 3 次（间隔 20 s）仍不满足就报错退出。
  这是为了防 502 窗口重演：**VM 一重启，gate 进程和隧道 unit 就没了**，链断着
  开跑只会把题目批量清零。报错时先在 VM 上执行
  `bash ~/workspace/ple/gate-tunnel/install.sh` 恢复链路、验证后再重跑
  workflow。（本说明写作时实测：无 key 探活返回 401，链是活的。）
- 单 job 超时设 350 分钟（GitHub-hosted 上限 360）。注意单题 agent 上限本身
  就是 6 h（kit `AGENT_TIMEOUT_SEC`），极端情况下一题就能吃满一个 job ——
  run.py 每 30 s 落盘 `results.json`，且 artifact 无条件上传，已完成的题不会丢，
  超时后用 `only_batch` 补跑该批即可（已测过的题会在 results 里，补跑时按需
  用 `--tasks` 进一步缩小，本 workflow 的批次粒度已尽量小）。

## 6. 批次与预计时长（估计值，不是承诺）

依据：wind 在 gege 实测 83 分钟；checks 题按每题 20–60 分钟估；rubric 题按
30–90 分钟估，另加世界镜像冷构建（约 17 GB 总量，单镜像构建预算 1 h，
同一 job 内只构建一次，所以 rubric 批不要再拆细到单题）。

| 批次 | 题数 | 类型 | 预计时长 |
|---|---|---|---|
| r1-wind | 1 | checks（冒烟重跑） | 1.5–2 h |
| r1-rest | 2 | checks + rubric（冒烟重跑） | 1–2.5 h |
| b1a | 4 | checks | 2–3.5 h |
| b1b | 4 | checks | 2–3.5 h |
| b1c | 2 | checks（seismic 是 wind 的同类重题，故小批） | 2–3 h |
| b2 | 3 | checks-judge | 1.5–3 h |
| b3a | 4 | rubric（含世界镜像冷构建） | 3–4.5 h |
| b3b | 4 | rubric | 3–4.5 h |
| b3c | 5 | rubric | 3.5–5 h |
| **合计** | **29** | | **约 21–31 h（串行，跨 9 个 job）** |

## 7. 跑完之后：回收 artifacts 并回填 kit check

1. 每批 job 结束都会产出一个 artifact `ple-eval-<批次名>`（保留 30 天，尽快下）：
   内含 `kit/runs/<批次>/results.json`、`export.json`、`artifacts/`（该批的导出
   产物）、`attempt*/harbor.log`，以及 `my-harness-ds/artifacts/`。在 workflow
   run 页面底部 Artifacts 区逐个下载，或用 `gh run download` 按名拉取。
2. 回填本地正式入口（在 VM 上）：把 9 批 artifact 里的
   `my-harness-ds/artifacts/` 内容**合并**（每批只含自己那几题，互不重叠）到
   `~/workspace/ple/my-harness-ds/artifacts/`；各批 `results.json` 一并归档到
   `~/workspace/ple/` 下留底（分数汇总以各批 results.json 为准）。
3. 验证 artifacts 完整性并让 kit check 的 artifacts 阶段转 PASS：
   ```bash
   cd ~/workspace/ple/kit
   uv run python eval/run.py --artifacts ../my-harness-ds
   uv run python -m kit check ../my-harness-ds \
     --env-file <本地 env 文件> \
     --model-base-url https://gate.chuangda.abrdns.com:8443/v1
   ```
   （`--artifacts` 离线核对导出产物；`kit check` 的其余阶段已在 gege 全 PASS
   过，这里主要确认 artifacts 阶段由 WARN 变 PASS。）
4. 失败题处理：`results.json` 里 `measured=false` 的题，先看该批 `harbor.log`
   区分是 gate/网络故障（修链后 `only_batch` 补跑）还是 harness 真实失败
   （记入失败分析，Phase 1 writeup 要 ≥3 个失败案例，这些都是素材）。

## 8. 已知风险（先说清，不藏着）

- **内存**：kit 对最大题的槽位口径是 16.25 GB（任务容器最高 12 GB + serve
  4.25 GB），runner 只有 ~15 GB。gege 只有 7.8 GB 也跑完了冒烟的 checks 题，
  但 rubric 世界题更重，若某题 OOM 被杀，results 里会是 unmeasured —— 到时
  只能换更大 runner（付费）或把该题单独处理，本方案内无解，先标记。
- **磁盘**：rubric 世界镜像约 17 GB，workflow 已加清磁盘步骤（删 dotnet /
  android / ghc 等预装件再 prune），job 里还会打印 `df -h` 供核对。
- **gate 是单点**：整轮 20+ 小时里 VM 不能重启、不能断网；跑之前确认 VM 状态，
  跑期间 gate-check 只在开跑时查一次，长批次中途链断仍会零掉当批剩余题 ——
  靠 results 落盘 + 补跑兜底。
- **数据集版本**：run.py 每次用数据集最新 commit 并记录进 results.json；
  9 批若跨了数据集更新，results 里的 `tasks_revision` 会不一致，汇总时以
  各批记录为准（dev_set.yaml 里钉的导出版本是
  `b3857a3fea39a695e18f845d4a88f29442e96e75`）。

## 9. 本地自检结果（2026-12-03 本机已跑）

- `diff -r` 验证 `kit/`、`my-harness-ds/` 副本与源逐文件一致。
- workflow YAML 可解析（jobs/触发/串行策略断言通过）；全部 `run:` 块经
  `bash -n` 语法检查通过；workflow 里用的 jq 矩阵变换命令本地实跑无误。
- `python3 scripts/dry-run-plan.py`：29 题恰好覆盖一次、无重复无遗漏，
  9 批命令全部打印无误。
- 仓库内无 `.env`/密钥文件、无大于 500 KB 的文件；所有
  `MODEL_API_KEY=` 出现处均为占位符或从 Secrets 注入。
- gate 公网探活（无 key）返回 401，链路当前健康。
