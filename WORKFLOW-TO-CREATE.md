# WORKFLOW-TO-CREATE — 把 ple-eval.yml 放进 GitHub 仓库的唯一人工步骤

## 为什么要你在网页上建这个文件

Muse 的 GitHub App 没有权限推送 `.github/workflows/*`（会 403）。
仓库的其余全部内容（`kit/`、`my-harness-ds/`、`batches.json` 等）都可以由主
agent 用连接器/git 推上去，**只有这一个 workflow 文件**需要你在 GitHub 网页上
亲手创建一次。创建之后，之后的修改也可以继续走网页，或者你给仓库换一个有
workflows 权限的推送方式再说。

## 创建步骤（仓库建好、其余文件推完之后做）

1. 打开仓库主页，点 **Add file → Create new file**。
2. 文件名输入框里逐字输入：

   ```
   .github/workflows/ple-eval.yml
   ```

   （输入 `/` 时 GitHub 会自动建目录。路径或文件名错一个字，workflow 就不会出现。）
3. 把下面代码块里的 YAML **全文**粘贴进编辑器（一字不改；它与仓库里
   `workflows-source/ple-eval.yml` 逐字相同，那份是留档副本，不会被 Actions 执行）。
4. 点 **Commit changes** 提交到默认分支（main）。
5. 点仓库顶部 **Actions** 标签：应能看到 workflow **“PLE dev-set eval
   (DeepSeek scratch harness)”**。看不到就说明第 2 步路径写错了，删掉重建。

## 提交前还要配好两个 Secret（不配 workflow 会在第一步就报错停下）

仓库 **Settings → Secrets and variables → Actions → New repository secret**，
逐个添加（值不要发到聊天里，细节见 MIGRATION-GHA.md 的 Secrets 表）：

- `PLE_GATE_KEY`
- `HF_TOKEN`

可选变量（Variables 标签页）：`PLE_GATE_BASE_URL` —— 不设就用默认值
`https://gate.chuangda.abrdns.com:8443`，一般不用动。

## YAML 全文（粘贴这一整段）

```yaml
name: PLE dev-set eval (DeepSeek scratch harness)

# Runs the kit's eval/run.py for the ple-ds-scratch entry (DeepSeek via the
# public gate) on GitHub-hosted runners, in serial batches from batches.json.
# The workflow file must live at .github/workflows/ple-eval.yml in the repo;
# see WORKFLOW-TO-CREATE.md for why it is created through the GitHub web UI.

on:
  workflow_dispatch:
    inputs:
      only_batch:
        description: "Run only this batch (a name from batches.json); leave empty to run all batches serially"
        required: false
        default: ""
        type: string

permissions:
  contents: read

env:
  # Public gate endpoint: Caddy on the HK ECS -> reverse SSH tunnel -> VM gate.
  # Only the path is public; the key stays in the PLE_GATE_KEY secret.
  # Override with the Actions variable PLE_GATE_BASE_URL if the gate ever moves.
  GATE_BASE_URL: ${{ vars.PLE_GATE_BASE_URL || 'https://gate.chuangda.abrdns.com:8443' }}
  HARBOR_VERSION: "0.20.0"

# Never let two eval runs share the gate / DeepSeek account at once.
concurrency:
  group: ple-eval
  cancel-in-progress: false

jobs:
  gate-check:
    name: Gate health check
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Probe gate (expect 401 without key, 200 with key)
        env:
          PLE_GATE_KEY: ${{ secrets.PLE_GATE_KEY }}
        run: |
          set -u
          if [ -z "${PLE_GATE_KEY:-}" ]; then
            echo "::error::Repository secret PLE_GATE_KEY is not set. Add it under Settings > Secrets and variables > Actions (value = the gate key from ~/workspace/ple/gate.env on the Muse VM)."
            exit 1
          fi
          ok=0
          for i in 1 2 3; do
            code_no_key=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$GATE_BASE_URL/v1/models" || echo 000)
            code_key=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 -H "Authorization: Bearer $PLE_GATE_KEY" "$GATE_BASE_URL/v1/models" || echo 000)
            echo "attempt $i: no-key HTTP $code_no_key, with-key HTTP $code_key (want 401 / 200)"
            if [ "$code_no_key" = "401" ] && [ "$code_key" = "200" ]; then ok=1; break; fi
            sleep 20
          done
          if [ "$ok" != "1" ]; then
            echo "::error::Gate chain unhealthy at $GATE_BASE_URL. Most likely cause: the Muse VM restarted and wiped the gate + reverse-tunnel systemd units (VM restarts do exactly this). On the VM run: bash ~/workspace/ple/gate-tunnel/install.sh, verify the chain, then re-run this workflow. Failing fast on purpose: a dead gate mid-run zeroes tasks with 502s (this already cost two tasks once)."
            exit 1
          fi
          echo "Gate healthy: 401 without key, 200 with key."

  plan:
    name: Plan batches
    needs: gate-check
    runs-on: ubuntu-latest
    timeout-minutes: 5
    outputs:
      matrix: ${{ steps.plan.outputs.matrix }}
    steps:
      - uses: actions/checkout@v4
      - id: plan
        name: Build batch matrix from batches.json
        env:
          ONLY_BATCH: ${{ inputs.only_batch }}
        run: |
          if [ -n "$ONLY_BATCH" ]; then
            matrix=$(jq -c --arg b "$ONLY_BATCH" '{include: [.batches[] | select(.name == $b) | {name: .name, tasks: (.tasks | join(","))}]}' batches.json)
            count=$(echo "$matrix" | jq '.include | length')
            if [ "$count" != "1" ]; then
              echo "::error::Unknown batch '$ONLY_BATCH'. Valid names are in batches.json."
              exit 1
            fi
          else
            matrix=$(jq -c '{include: [.batches[] | {name: .name, tasks: (.tasks | join(","))}]}' batches.json)
          fi
          echo "matrix=$matrix" >> "$GITHUB_OUTPUT"
          echo "$matrix" | jq .

  eval:
    name: Eval ${{ matrix.name }}
    needs: plan
    runs-on: ubuntu-latest
    # GitHub-hosted jobs are capped at 360 min; keep headroom for upload.
    timeout-minutes: 350
    strategy:
      fail-fast: false
      # Serial: batches share one gate and one DeepSeek account.
      max-parallel: 1
      matrix: ${{ fromJSON(needs.plan.outputs.matrix) }}
    steps:
      - uses: actions/checkout@v4

      - name: Free disk space (rubric world images total ~17 GB)
        run: |
          sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc /opt/hostedtoolcache/CodeQL || true
          sudo docker image prune -af || true
          df -h /

      - name: Install uv and Harbor 0.20.0
        run: |
          curl -LsSf https://astral.sh/uv/install.sh | sh
          echo "$HOME/.local/bin" >> "$GITHUB_PATH"
          export PATH="$HOME/.local/bin:$PATH"
          uv tool install "harbor==$HARBOR_VERSION" --with websockets
          docker info --format 'docker server {{.ServerVersion}}'

      - name: Write kit/local.env from secrets (values never printed)
        env:
          PLE_GATE_KEY: ${{ secrets.PLE_GATE_KEY }}
          HF_TOKEN: ${{ secrets.HF_TOKEN }}
        run: |
          if [ -z "${PLE_GATE_KEY:-}" ]; then
            echo "::error::Repository secret PLE_GATE_KEY is not set."
            exit 1
          fi
          if [ -z "${HF_TOKEN:-}" ]; then
            echo "::error::Repository secret HF_TOKEN is not set. Add a Hugging Face read token for the account that has access to google/physical-engineerings-last-exam."
            exit 1
          fi
          umask 077
          {
            printf 'MODEL_API_KEY=%s\n' "$PLE_GATE_KEY"
            printf 'HF_TOKEN=%s\n' "$HF_TOKEN"
          } > kit/local.env
          echo "kit/local.env written from secrets (contents hidden)."

      - name: Run eval batch ${{ matrix.name }}
        id: eval
        # run.py exits 1 when any task is unmeasured; still upload results.
        continue-on-error: true
        working-directory: kit
        run: |
          uv run python eval/run.py ../my-harness-ds \
            --env-file local.env \
            --model-base-url "$GATE_BASE_URL/v1" \
            --tasks "${{ matrix.tasks }}" \
            --trials 1 \
            --out "runs/${{ matrix.name }}"

      - name: Upload batch results and exported artifacts
        if: always()
        uses: actions/upload-artifact@v4
        with:
          name: ple-eval-${{ matrix.name }}
          path: |
            kit/runs/${{ matrix.name }}/results.json
            kit/runs/${{ matrix.name }}/export.json
            kit/runs/${{ matrix.name }}/artifacts/**
            kit/runs/${{ matrix.name }}/attempt*/harbor.log
            my-harness-ds/artifacts/**
          if-no-files-found: warn
          retention-days: 30

      - name: Mark job failed if the eval step failed
        if: steps.eval.outcome == 'failure'
        run: |
          echo "::error::eval/run.py exited non-zero for batch ${{ matrix.name }}: at least one task is unmeasured or hit an evaluator fault. The batch results were uploaded above; inspect results.json, then re-run just this batch via only_batch=${{ matrix.name }}."
          exit 1
```

## 建完之后怎么跑

Actions 标签 → 左侧选 “PLE dev-set eval (DeepSeek scratch harness)” →
**Run workflow** → `only_batch` 留空 = 9 个批次串行全跑；填批次名
（如 `r1-wind`）= 只跑那一批（补跑失败批次用）。每批预计时长和结果回收
方法见 MIGRATION-GHA.md。
