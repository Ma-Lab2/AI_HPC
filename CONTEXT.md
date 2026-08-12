# CONTEXT.md

Domain glossary for AI_HPC. Terms here are the project's ubiquitous language.

## Glossary

### WSL 入口 (`hpc.sh`)
外仓与 agent 调用连接层的**唯一推荐接口**。日常会话、传输、远端命令、配额均经此入口。

### 传输清单应用 (`transfer-apply`)
校验外仓 `hpc_transfer.toml`（`hpc_transfer.v1`），规划本地/远端路径对，再复用 `upload`/`download` 传输。**仅**经 WSL `hpc.sh`。`--phase` 默认 `upload`；stage-keyed `download_default` 时 download 须 `--stage`。v1 拒绝 glob 模式与 `download_optional`。Windows `hpc_wsl.ps1` 误调时 **软拒绝**（同 quota 策略）。

### 配额 JSON (`quota-json`)
在 login 节点执行集群 `quota_tool` 后，将原始输出解析成固定 schema 的 JSON（stdout 仅 JSON）。供外仓 preflight 消费。

**决策（2026-08-12）：** `quota` / `quota-json` **仅**经 WSL 入口暴露。Windows `hpc_wsl.ps1` 不再提供这两项；解析只保留 `scripts/hpc_quota_lib.py`。误调 Windows 时 **软拒绝**（接受 action 名，再 `throw` 指向 `hpc.sh`），而非从 ValidateSet 直接剔除。#2 同步为 `convert_to_quota_json` 增加夹具单测（GPFS / Lustre / `parse_failed`）；夹具用**手写最小样例**（锁解析契约；现网兼容另用真机 `quota-json`）。同一切片内更新文档，去掉 Windows 配额调用示例。单测用 **stdlib `unittest`**（`python -m unittest`）。

### 配额解析状态
`quota-json` 的 `status` 取值：
- `ok` — 已解析出用量字段
- `parse_failed` — 远端命令成功，但输出格式无法识别（带 `raw_output`）
- `failed` — 远端命令未成功（由 `hpc.sh` 组 JSON，不经解析器）

### Windows 残留入口 (`hpc_wsl.ps1`)
过渡期遗留。彻底整改目标下，最终只保留本机无法在 WSL 完成的能力（例如 DPAPI 密码、提权修路由）。不作为超算作业/配额的调用面。

### 集群配置 (`hpc_ai_config.v1`)
每集群一份 JSON：`configs/hpc_ai_config.<cluster>.json`（本地、gitignore）。仓库提交 `*.example.json` 无 PII 模板 + `schemas/hpc_ai_config.v1.json`。加载/校验 seam：`scripts/hpc_config_lib.py` 的 `load_config` / `resolve_config_path`；CLI：`validate_config.py`。路径只认 `AI_HPC_ROOT` / `AI_HPC_WIN_ROOT`，禁止硬编码个人路径。
