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
连接层中判定就绪、重建、查询与关闭 SSH 会话的权威。Data / Login 两侧同一契约。`hpc.sh` 是调用它的 CLI 壳；建连交互（密码 + TOTP）仍由建连助手执行，但不对外暴露第二套就绪语义。网络路径（banner / 修路由）由 `hpc.sh` 在调用会话库 **之前** 处理，不属本模块。
_Avoid_: 在 PowerShell 再实现一套 ensure/ready；把 SSH 选项/probe 方言或传输重试并进本模块（方言属 SSH 控制核；payload 重试仍留 `hpc.sh`）；会话库内部修 VPN/路由。

**决策（2026-08-13，#1 grill）：** 抽出独立会话库（实现落点 `hpc_session_lib.py`）。`hpc.sh` 变薄 wrapper。`transport_ssh` / `transport_scp` 本切片仍可由 bash 调 SSH/SCP，但必须先经该库 `ensure`。Windows 只留 DPAPI 与提权修路。

### 建连助手
会话模块在某一侧非 `healthy`、需要新建 ControlMaster 时拉起的程序（实现落点 `hpc_ssh_interactive.py`）。校园门户的 SSH 仍用 keyboard-interactive：会问门户密码和 TOTP。有凭据时由本程序**自动填入**（密码来自凭据模块，TOTP 码在提问当时生成），人不用打字。无 TOTP 种子时才在终端手输验证码。不是就绪权威，也不保存凭据。
_Avoid_: 把本程序理解成「每次连超算还要人输入密码」；把「interactive」当成第二套 `ensure-session`；让助手自己解密 DPAPI 或读 TOTP 种子（取出属凭据模块）；把助手并进 SSH 控制核。

### 会话公开接缝
会话库独占就绪判定、ensure、status、close、open。载荷命令只经 `transport_ssh` / `transport_scp`（内部先 ensure）。upload / download / run / quota / transfer-apply 不得直接 `ssh`/`scp`。doctor / session-status / watchdog 只消费会话库或 CLI `ensure-session`，不复制 probe。控制面 check/probe/exit 由 SSH 控制核执行；会话库对外仍不暴露它们。
_Avoid_: 在 action 里旁路调用 `ssh`；在会话库 / 建连助手 / bash 再写一份 probe。

**决策（2026-08-13，#1 grill）：** 公开接缝取 **A**（两层、禁止旁路）。

**决策（2026-08-13，#1 grill）：** 会话库测试取 **A**：stdlib `unittest` + 注入假 SSH，锁三态与 ensure 分支；不在单测连真集群。真机稳定性矩阵（含 VPN 热恢复）改走 WSL `ensure-session`，不作本模块回归门禁。

**决策（2026-08-13，#1 grill）：** ensure 范围取 **A**：CLI / watchdog 仍要两侧都 healthy；transport 只 ensure 本次角色。

**决策（2026-08-13，#1 grill）：** 网络与会话拆开（**A**）：会话库不管 banner/修路；`hpc.sh` 的 `ensure-session` / transport 重试先 `ensure_network` 再调会话库。

**决策（2026-08-13，#1 grill）：** 公开建连动词只留 `ensure-session`。`connect` 废弃（软拒绝并指向 `ensure-session`）；smoke / 稳定性矩阵改调 `ensure-session`。不保留同能力双入口。

**决策（2026-08-13，#1 grill）：** 消费者切流取 **A**：同一切片抽出会话库并切完 doctor / transport / Windows 委托与删除；不留 bash/Python 双 ready 过渡。watchdog 与 transfer-apply 保持现有调用方式（CLI / transport），内部改走新接缝。

### SSH 控制核
连接层中 OpenSSH **控制面**的权威：选项向量、ControlPath 身份（含配置中的 TCP 端口），以及执行 `-O check` / probe / `-O exit`（含 stale socket 路径）。返回控制面事实（control 是否在、probe 是否通过），由会话模块映射为就绪三态。不是 payload `ssh`/`scp`，也不是网络修复。PTY 建连仍留建连助手；建连后 probe 走本核。
_Avoid_: 输出 `healthy` / `stale` / `missing`；只交选项字符串而让三处各自起 ssh、各自解释 probe；本切片把 transport 重试或 `ensure_network` 收进本核；把本核并进会话模块；在 bash 手写第二份 `SSH_OPTS`；每次载荷再起一次 Python 要 flags；把 ControlPath/socket 端口写死为 `:22`。

**决策（2026-08-13，#4 grill）：** 核 vs 会话取 **A**：独立薄核。会话模块继续独占就绪；payload 传输仍由 bash 执行。

**决策（2026-08-13，#4 grill）：** 核接缝取 **C**：控制面由核执行。会话库生产 backend 委托本核；核不输出就绪态。

**决策（2026-08-13，#4 grill）：** bash 载荷选项取 **A**：`hpc.sh` 启动时向核取一次选项向量，`transport_*` 复用该数组。不在 bash 手写第二份；不每次 `ssh`/`scp` 再起 Python；本切片不把载荷执行搬进核。

**决策（2026-08-13，#4 grill）：** 控制核测试取 **A**：stdlib `unittest` + 注入假 OpenSSH（argv / stdout / rc），锁选项、probe 判定、check/exit、socket 路径。会话库测试仍用 FakeSshBackend、不经核。不连真集群。

**决策（2026-08-13，#4 grill）：** probe 通过取 **A**：`rc=0` 且 stdout 含 marker 与 hostname token。interactive 向此口径看齐，不用 stdout+stderr 拼文。

**决策（2026-08-13，#4 grill）：** TCP 端口取 **B**：核从配置纳入 `hpc_tcp_port`（`ssh -p` 与 ControlPath `%p` / stale socket 一致）。不在本切片加 `ConnectTimeout` / `BatchMode`。

### 网络路径
到 Data 与 Login 的校园网可达：SSH banner 可读即为路径通。banner 通 = TCP 连上且读到的 ident 以 `SSH-` 开头（TCP 连不上可短定为不通）。**两端**都通才算路径通。失败原因面向人（无校园路径、VPN 过期、需提权修路）。不是会话就绪，也不是 OpenSSH 控制面。改 Windows 路由表属修路实现，不属本模块。WSL 侧由本模块执行 banner；Windows 修路内环可用本机探测，但必须同一契约。
_Avoid_: 以 TCP:22 通充当路径通；把 banner 并进 `healthy`/`stale`/`missing`；把本模块并进会话模块或 SSH 控制核；本切片把 `ensure_network` 的 wait 循环或 UAC 收进本模块；在 WSL 改路由表；提权进程经 WSL 探 banner；Windows 内环另写一套通过谓词；把修路内部 Action 当作对人的失败态。

**决策（2026-08-13，#6 grill）：** 路径 vs 会话/核取 **A**：独立薄模块。会话继续独占就绪；控制核继续独占 OpenSSH 控制面；改路由仍 Windows；`ensure_network` 编排仍留 `hpc.sh`。

**决策（2026-08-13，#6 grill）：** 路径接缝取 **C**：模块在 WSL 侧执行 banner 并给出结构化失败原因。Windows 修路内环用同契约的本机探测；提权进程不经 WSL 探 banner。

**决策（2026-08-13，#6 grill）：** banner 通过取 **A**：ident 以 `SSH-` 开头。不以 `SSH-2.0-` 为谓词；不以 TCP:22 通为路径通。

**决策（2026-08-13，#6 grill）：** 路径范围取 **A**：`ensure_network` / `probe-network` / doctor / 修路成功都要求 Data 与 Login 两端 banner 通。transport 先过路径，再只 ensure 一侧会话。

**决策（2026-08-13，#6 grill）：** 失败分类取 **A**：对外三态 `no_campus_path` / `vpn_expired` / `needs_elevation`。校内 Anycast 且能无提权钉 `/32` 由 agent 修，不进人失败态。

**决策（2026-08-13，#6 grill）：** 网络路径测试取 **A**：stdlib `unittest` + 注入假 TCP/适配器事实，锁 `SSH-` 谓词、两端都通、三态夹具。不连真集群；不以稳定性矩阵为单测门禁；不经 `hpc.sh` 开第二套 CLI 缝。Windows 内环不另起 Pester。

**决策（2026-08-13，#6 grill）：** 消费者切流取 **A**：同切片切完 WSL doctor / `probe-network` / `ensure_network`；删除 bash 内联 banner 与分类。Windows 内环改同一 `SSH-` 契约；`probe-network` 委托 WSL；`repair-routes` / `repair-routes-elevated` 仍本机。不留双探测过渡。

### 网络路径失败原因
路径不通时给人看的原因：
- `no_campus_path` — 无校园路径（去开校园网 / Ivanti）
- `vpn_expired` — Ivanti 在但 banner 仍失败（重连校园 VPN）
- `needs_elevation` — 需 UAC 才能改 `/32`
_Avoid_: 把 Windows 修路内部 Action 当作对外原因；只报 unreachable 不分类。

### 凭据模块
连接层中取出门户密码与 TOTP 的权威。在 WSL 侧执行取出：密码经 Windows 解密 adapter；TOTP 码在验证码提示出现时生成（含窗口边界等待）。会话模块决定何时建连；只有建连助手向本模块要门户密码明文和 TOTP 码。会话可用「密码是否已配置」做快失败，不取出口令。Windows 残留入口仍负责 DPAPI **写入**（set/status/clear），不提供取密 CLI。doctor 只问配置是否有效，不拿明文。种子明文不对外。不经 `HPC_SSH_PASSWORD` / `HPC_SSH_OTP` 搬运。不是会话就绪，也不是 OpenSSH 控制面或网络路径。
_Avoid_: 把本模块并进会话模块或建连助手；本切片把建连、就绪或 UAC 收进本模块；在会话库或 bash 再写一份取出；公开 Windows get-password；把门户密码迁到 WSL；两边各留一套取出；在 ssh 启动前预生成 TOTP 码；对外交出 TOTP 种子；会话模块读取或转发门户密码明文；用环境变量在进程间传密码。

**决策（2026-08-13，#5 grill）：** 凭据 vs 会话/助手取 **A**：独立薄模块。会话继续独占就绪；建连助手继续填 PTY；Windows 继续独占 DPAPI 写入。

**决策（2026-08-13，#5 grill）：** 凭据接缝取 **A**：模块在 WSL 取出。密码走 DPAPI adapter；TOTP 走本机种子。Windows 只留 set/status/clear。doctor 问模块配置状态，不拿明文。

**决策（2026-08-13，#5 grill）：** 模块对外取 **A**：提供门户密码，以及提示出现时生成 TOTP 码。不交出种子。不在 open 时预生成码。

**决策（2026-08-13，#5 grill）：** 明文可见范围取 **A**：只有建连助手向模块要门户密码。会话不取出口令；取消 `HPC_SSH_PASSWORD` / `HPC_SSH_OTP` 搬运。

**决策（2026-08-13，#5 grill）：** 凭据测试取 **A**：stdlib `unittest` + 注入假密码仓库与假种子/时钟。锁已配置/缺密、生码与窗口边界等待。会话单测不经本模块。不解密真 DPAPI；不以真机 ensure 为单测门禁；不另起 Pester。

**决策（2026-08-13，#5 grill）：** 消费者切流取 **A**：同切片切完会话（不再解密）、建连助手（只向模块要密码和 TOTP 码）、doctor（配置状态走模块）。删除 env 传密与 bash `Test-Path`。Windows set/status/clear 仍本机。不留第二套取出。

### 门户密码
SSH 建连时填给校园门户的口令。由凭据模块取出，且仅建连助手在填写提示时获取。写入仍只在 Windows DPAPI。不是 TOTP。
_Avoid_: 把门户密码存进 WSL；把 set-password 做成 WSL action；把密码和 TOTP 种子当成同一种秘密；会话模块持有或转发明文。

### TOTP 种子
生一次性验证码用的本地秘密。存在 WSL；由凭据模块确认有效并用来生码。种子本身不发给 SSH，也不交给会话或建连助手。
_Avoid_: 把种子当口令放进环境变量；把种子和门户密码合成一份存储；对外 API 返回种子字符串。

### TOTP 码
由种子派生的一次性验证码。只在 PTY 验证码提示出现时由凭据模块生成。
_Avoid_: 在启动 ssh 之前生成并传递；把码和门户密码一次性打包给会话。

### 集群配置 (`hpc_ai_config.v1`)
每集群一份 JSON：`configs/hpc_ai_config.<cluster>.json`（本地、gitignore）。仓库提交 `*.example.json` 无 PII 模板 + `schemas/hpc_ai_config.v1.json`。加载/校验 seam：`scripts/hpc_config_lib.py` 的 `load_config` / `resolve_config_path`；CLI：`validate_config.py`。路径只认 `AI_HPC_ROOT` / `AI_HPC_WIN_ROOT`，禁止硬编码个人路径。
