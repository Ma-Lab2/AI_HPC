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

**决策（2026-08-12，#1 grill）：** Windows OTP 弹窗路径 **立刻删除**（`open-session-popup`、`hpc_otp_session_window.ps1` 及 launcher）。`ensure-session` **只委托** WSL `hpc.sh`（TOTP 自动或交互手输）。无种子不回退 popup。S5 等矩阵不再依赖 `otp_popup_count`；VPN 热恢复验收改为走 WSL `ensure-session`。同名会话能力（`session-status` / `close-session` / `check-session`）同样委托 `hpc.sh`。`connect` / `open-session` / `open-session-host` / `probe-session` 删除或软拒绝（`connect` 指向 `ensure-session`）。PowerShell 会话实现（`hpc_session_lib.ps1` 中的 ready/ensure/open）删除，不留第二套语义。

### SSH 会话就绪（Readiness）
对 **Data** 与 **Login** 各自判定。单一契约：`healthy` = ControlMaster 存活且 remote probe 通过；`stale` = ControlMaster 在但 probe 失败；`missing` = 无可用 ControlMaster。probe 通过 = ssh 退出 0 **且 stdout**（不含 stderr）同时含约定 marker 与 hostname token。`ensure` 仅在非 `healthy` 时重建该侧。网络路径（banner / VPN）不并入会话就绪。CLI `ensure-session` / watchdog 成功条件是 **Data 与 Login 都 healthy**；`transport_ssh` / `transport_scp` 只 ensure **本次用到的那一侧**。公开建连动词只留 `ensure-session`。
_Avoid_: 仅以 ControlMaster 或 TCP:22 充当“会话健康”；把 banner/VPN 指纹并进 session healthy；upload 因 Login stale 而重建 Login；把 `connect` 当作第二套建连入口；用 stderr 或仅凭退出码判定 probe 通过。

**决策（2026-08-12，#1 grill）：** 就绪定义取 **A**（上表）。Windows 侧与 WSL / `session-status` / `connection.md` 必须同义；不得保留“healthy = 仅 control”的并行语义。

### 会话模块
连接层中判定就绪、重建、查询与关闭 SSH 会话的权威。Data / Login 两侧同一契约。`hpc.sh` 是调用它的 CLI 壳；建连交互（密码 + TOTP）仍由 interactive 助手执行，但不对外暴露第二套就绪语义。网络路径（banner / 修路由）由 `hpc.sh` 在调用会话库 **之前** 处理，不属本模块。
_Avoid_: 在 PowerShell 再实现一套 ensure/ready；把 SSH 选项/probe 方言或传输重试并进本模块（方言属 SSH 控制核；payload 重试仍留 `hpc.sh`）；会话库内部修 VPN/路由。

**决策（2026-08-13，#1 grill）：** 抽出独立会话库（实现落点 `hpc_session_lib.py`）。`hpc.sh` 变薄 wrapper。`transport_ssh` / `transport_scp` 本切片仍可由 bash 调 SSH/SCP，但必须先经该库 `ensure`。Windows 只留 DPAPI 与提权修路。

### 会话公开接缝
会话库独占就绪判定、ensure、status、close、open。载荷命令只经 `transport_ssh` / `transport_scp`（内部先 ensure）。upload / download / run / quota / transfer-apply 不得直接 `ssh`/`scp`。doctor / session-status / watchdog 只消费会话库或 CLI `ensure-session`，不复制 probe。控制面 check/probe/exit 由 SSH 控制核执行；会话库对外仍不暴露它们。
_Avoid_: 在 action 里旁路调用 `ssh`；在会话库 / interactive / bash 再写一份 probe。

**决策（2026-08-13，#1 grill）：** 公开接缝取 **A**（两层、禁止旁路）。

**决策（2026-08-13，#1 grill）：** 会话库测试取 **A**：stdlib `unittest` + 注入假 SSH，锁三态与 ensure 分支；不在单测连真集群。真机稳定性矩阵（含 VPN 热恢复）改走 WSL `ensure-session`，不作本模块回归门禁。

**决策（2026-08-13，#1 grill）：** ensure 范围取 **A**：CLI / watchdog 仍要两侧都 healthy；transport 只 ensure 本次角色。

**决策（2026-08-13，#1 grill）：** 网络与会话拆开（**A**）：会话库不管 banner/修路；`hpc.sh` 的 `ensure-session` / transport 重试先 `ensure_network` 再调会话库。

**决策（2026-08-13，#1 grill）：** 公开建连动词只留 `ensure-session`。`connect` 废弃（软拒绝并指向 `ensure-session`）；smoke / 稳定性矩阵改调 `ensure-session`。不保留同能力双入口。

**决策（2026-08-13，#1 grill）：** 消费者切流取 **A**：同一切片抽出会话库并切完 doctor / transport / Windows 委托与删除；不留 bash/Python 双 ready 过渡。watchdog 与 transfer-apply 保持现有调用方式（CLI / transport），内部改走新接缝。

### SSH 控制核
连接层中 OpenSSH **控制面**的权威：选项向量、ControlPath 身份（含配置中的 TCP 端口），以及执行 `-O check` / probe / `-O exit`（含 stale socket 路径）。返回控制面事实（control 是否在、probe 是否通过），由会话模块映射为就绪三态。不是 payload `ssh`/`scp`，也不是网络修复。interactive 的 PTY 建连仍留助手；建连后 probe 走本核。
_Avoid_: 输出 `healthy` / `stale` / `missing`；只交选项字符串而让三处各自起 ssh、各自解释 probe；本切片把 transport 重试或 `ensure_network` 收进本核；把本核并进会话模块；在 bash 手写第二份 `SSH_OPTS`；每次载荷再起一次 Python 要 flags；把 ControlPath/socket 端口写死为 `:22`。

**决策（2026-08-13，#4 grill）：** 核 vs 会话取 **A**：独立薄核。会话模块继续独占就绪；payload 传输仍由 bash 执行。

**决策（2026-08-13，#4 grill）：** 核接缝取 **C**：控制面由核执行。会话库生产 backend 委托本核；核不输出就绪态。

**决策（2026-08-13，#4 grill）：** bash 载荷选项取 **A**：`hpc.sh` 启动时向核取一次选项向量，`transport_*` 复用该数组。不在 bash 手写第二份；不每次 `ssh`/`scp` 再起 Python；本切片不把载荷执行搬进核。

**决策（2026-08-13，#4 grill）：** 控制核测试取 **A**：stdlib `unittest` + 注入假 OpenSSH（argv / stdout / rc），锁选项、probe 判定、check/exit、socket 路径。会话库测试仍用 FakeSshBackend、不经核。不连真集群。

**决策（2026-08-13，#4 grill）：** probe 通过取 **A**：`rc=0` 且 stdout 含 marker 与 hostname token。interactive 向此口径看齐，不用 stdout+stderr 拼文。

**决策（2026-08-13，#4 grill）：** TCP 端口取 **B**：核从配置纳入 `hpc_tcp_port`（`ssh -p` 与 ControlPath `%p` / stale socket 一致）。不在本切片加 `ConnectTimeout` / `BatchMode`。

### 集群配置 (`hpc_ai_config.v1`)
每集群一份 JSON：`configs/hpc_ai_config.<cluster>.json`（本地、gitignore）。仓库提交 `*.example.json` 无 PII 模板 + `schemas/hpc_ai_config.v1.json`。加载/校验 seam：`scripts/hpc_config_lib.py` 的 `load_config` / `resolve_config_path`；CLI：`validate_config.py`。路径只认 `AI_HPC_ROOT` / `AI_HPC_WIN_ROOT`，禁止硬编码个人路径。
