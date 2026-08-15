# CONTEXT.md

Domain glossary for AI_HPC. Terms here are the project's ubiquitous language.

## Glossary

### 共享连接层
本仓在小组内的定位：成员各自克隆，只负责到三集群的连接。不是工作面。
_Avoid_: 工作仓；算例仓；把本仓当日常打开的 Cursor 主根来做科学工作。

### 工作面
成员日常打开的求解器或工作仓。本地 AI 在工作面里调用本仓。
_Avoid_: 在本仓里放算例；把科学工作做进 AI_HPC。

### 外仓
某一成员的工作面仓。它调用本仓；本仓不引用外仓路径。本规格不改外仓。
_Avoid_: 把外仓路径写进本仓；本仓内嵌某个成员的算例；在本图里改 SMILEI 等外仓。

### 成员
克隆本仓、并持有自己一套门户凭据的人。凭据不在成员之间共享。
_Avoid_: 共用账号；把成员理解成只是 git 协作者。

### 成员运行面
本规格覆盖的机器形态：Windows + WSL，校园 VPN 在 Windows。
_Avoid_: Linux 桌面；纯 Windows；无 WSL。

### 单仓根
成员只维护一棵 WSL 工作树。公开只认 `AI_HPC_ROOT`。Windows 残留（DPAPI 写入、提权修路）不要求第二棵树，也不把整仓放到 Windows 盘。
_Avoid_: Windows 副本；`AI_HPC_WIN_ROOT`；外仓 `ai_hpc_win_root`；为 UAC 再克隆一份。

### 首次清单
成员已有 WSL 单仓根之后、进入日常零输入之前，必须由人做完的有限步骤：至少一个集群的集群配置、一步两次 CLI 存凭据、校园 VPN、一次 UAC 修路、外仓指针、用户级安装 Agent 说明书。
_Avoid_: 把克隆或「设 `AI_HPC_ROOT`」写成清单条目；缩成只填账号、密码、TOTP；三个集群都配齐才算完成；设 `AI_HPC_WIN_ROOT` 或维护 Windows 副本；打开 `hpc_wsl.ps1`；把密码与 TOTP 拆成两条命令；让 agent 对话框代收秘密；说明书只留仓内；把 watchdog 或学残留入口塞进最小清单。

### 日常零输入
首次清单完成后，门户密码与 TOTP 不再由人输入；工作面里的本地 AI 在需要时自行建连、传输、交作业。校园 VPN 过期仍要人重连，不属本仓能自动完成。
_Avoid_: 承诺 VPN 与 UAC 也无人干预；把缺首次清单当成日常失败。

### 外仓指针
外仓里指向该成员本仓克隆的本地配置（不入库）。程序经此找到本仓，再调 WSL 入口。只指向单仓根的 WSL 路径。
_Avoid_: 把本仓绝对路径提交进外仓 git；本仓 submodule；本仓 pip 包；再备一份 `ai_hpc_win_root`。

### 薄封装
外仓里的一小段程序：读外仓指针，用子进程调本仓 `hpc.sh`。本仓不提供库；外仓不 `import` 本仓。配额闸、campaign、算例根仍留在外仓。
_Avoid_: SDK；pip 包；submodule；把本仓代码当库来 import。

### 同一发布形式
发布给小组的就是去秘密后的同一仓。成员克隆后做首次清单，工作面经外仓指针由薄封装或 Agent 说明书调用。不是第二份「小组版」。
_Avoid_: 作者本地一套、发布另做一套；为成员重写调用方式。

### 发布落点
小组内的权威地址：GitHub 组织仓 `Ma-Lab2/AI_HPC`（Public）。与个人私有工作远端 `SphericalChicken320/AI_HPC` 不是同一落点。
_Avoid_: 以个人私有仓当组员 clone 地址；把个人仓 transfer 进组织；第二份「小组版」；GitHub Internal。

### 交接规格
本图目的地那份给下一手的文档：汇编已决后可单独拿走，再去改现行默认和写 Agent 说明书。不是成员 README，不是消费者契约，不是 ADR。
_Avoid_: 把规格当成使用手册；把契约或 ADR 当交接规格；在图内把规格写进 `docs/`。

### 成员 README
成员克隆后读的首页：本仓是共享连接层；人做的首次清单（含外仓指针与链上 Agent 说明书）。不是日常调用手册。
_Avoid_: 在 README 维护 action 目录；把 connection.md / ADR / 消费者契约抄进 README；把说明书里的日常步骤再写一遍。

### 调用方式
已冻结：外仓指针找到本仓，薄封装或 Agent 说明书按需调 WSL 入口。日常人在工作面，不打开本仓。
_Avoid_: 为「更自动」改成 SDK、submodule 或在本仓开科学会话。

### 现行默认
架构审已锁哪些写入规格去改（单仓根、残留入口、凭据人机面、首次清单不可约项）。代码已按该规格改；不推翻调用方式。
_Avoid_: 把现行默认当成不可改的最优；把架构审当成推倒谁调谁；把已落地的规格改动当成代码未变。

### Agent 说明书
本仓内一份给任意本地 agent 的说明书（`SKILL.md`）。技能名 `hpc`，仓内 `.agents/skills/hpc/`。教工作面里的 AI 按调用方式使用本仓。只规定首次清单完成后的日常；不带着做人做的那六步。不绑某一编辑器。仓内提交不够：工作面不扫本仓，须经首次清单链到 `~/.agents/skills/hpc`（或该产品等价路径）才会被发现。
_Avoid_: Cursor 专用 Skill；为每个 AI 产品各写一份；把说明书做成第二个仓；指望打开工作面就自动读到本仓里的 `SKILL.md`；把首次清单写进说明书当正向步骤；第二份技能；把外仓指针和说明书写成互斥的两种用法。

### WSL 入口 (`hpc.sh`)
外仓与 agent 调用连接层的**唯一推荐接口**。日常会话、传输、远端命令、配额均经此入口。

### 传输清单应用 (`transfer-apply`)
连接层中把外仓 `hpc_transfer.toml`（`hpc_transfer.v1`）做成真实传输的权威：plan 与 apply 同一 module。单文件 `upload` / `download` 也经本模块的 `apply_upload_op` / `apply_download_op`；`hpc.sh` 只做 CLI adapter。载荷经日常连接编排的 `ssh` / `put` / `get`（测试注入假 transport）。**仅**经 WSL `hpc.sh`；公开 action 名仍是 `transfer-apply` / `upload` / `download`。`--phase` 默认 `upload`；stage-keyed `download_default` 时 download 须 `--stage`。v1 拒绝 glob 模式与 `download_optional`。mkdir、目录叶子名、download 的 `as_file` 属本模块。Windows 残留入口不接受这些 action 名。
_Avoid_: 只 plan 不 apply；apply 或单文件叶子名留在 bash；本模块直接起 ssh/scp 旁路日常连接编排。

### 配额 JSON (`quota-json`)
在 login 节点执行集群 `quota_tool` 后，将原始输出解析成固定 schema 的 JSON（stdout 仅 JSON）。供外仓 preflight 消费。

**决策（2026-08-12）：** `quota` / `quota-json` **仅**经 WSL 入口暴露。解析只保留 `scripts/hpc_quota_lib.py`。#2 同步为 `convert_to_quota_json` 增加夹具单测（GPFS / Lustre / `parse_failed`）；夹具用**手写最小样例**（锁解析契约；现网兼容另用真机 `quota-json`）。同一切片内更新文档，去掉 Windows 配额调用示例。单测用 **stdlib `unittest`**（`python -m unittest`）。

**决策（2026-08-13，架构审）：** Windows 残留入口 ValidateSet 硬删作业/配额/过期会话等遗留 action 名（含 `quota` / `quota-json` / `transfer-apply`），不再软拒绝。公开只留密码三件与修路两件。「配额只走 WSL」不变。

### 配额解析状态
`quota-json` 的 `status` 取值：
- `ok` — 已解析出用量字段
- `parse_failed` — 远端命令成功，但输出格式无法识别（带 `raw_output`）
- `failed` — 远端命令未成功（由配额 JSON 组，不经 `hpc.sh` heredoc）

### Windows 残留入口 (`hpc_wsl.ps1`)
过渡期遗留。彻底整改目标下，最终只保留本机无法在 WSL 完成的能力（DPAPI 密码写入、提权修路由）。不作为超算作业/配额的调用面。不是第二棵仓树。
_Avoid_: 把残留入口当日常调用方式；为迁就 `-File` 把整仓放到 Windows 盘；Windows 副本。

**决策（2026-08-13，架构审）：** 残留公开 interface 只留 `set-password` / `password-status` / `clear-password` / `repair-routes` / `repair-routes-elevated`。其余 action 名从 ValidateSet 硬删。文档、契约、smoke、稳定性矩阵改走 `hpc.sh`；首次提权修路也走 `hpc.sh --action repair-routes-elevated`（内部再调残留）。

**决策（2026-08-12，#1 grill）：** Windows OTP 弹窗路径 **立刻删除**（`open-session-popup`、`hpc_otp_session_window.ps1` 及 launcher）。会话相关 action 名从残留 ValidateSet **硬删**；日常与验收只走 WSL `hpc.sh`（TOTP 自动或交互手输）。无种子不回退 popup。S5 等矩阵不再依赖 `otp_popup_count`；VPN 热恢复验收走 WSL `ensure-session`。PowerShell 会话实现（`hpc_session_lib.ps1` 中的 ready/ensure/open）删除，不留第二套语义。

### SSH 会话就绪（Readiness）
对 **Data** 与 **Login** 各自判定。单一契约：`healthy` = ControlMaster 存活且 remote probe 通过；`stale` = ControlMaster 在但 probe 失败；`missing` = 无可用 ControlMaster。probe 通过 = ssh 退出 0 **且 stdout**（不含 stderr）同时含约定 marker 与 hostname token。`ensure` 仅在非 `healthy` 时重建该侧。网络路径（banner / VPN）不并入会话就绪。CLI `ensure-session` / watchdog 成功条件是 **Data 与 Login 都 healthy**；日常连接编排的载荷只 ensure **本次用到的那一侧**。公开建连动词只留 `ensure-session`。
_Avoid_: 仅以 ControlMaster 或 TCP:22 充当“会话健康”；把 banner/VPN 指纹并进 session healthy；upload 因 Login stale 而重建 Login；把 `connect` 当作第二套建连入口；用 stderr 或仅凭退出码判定 probe 通过。

**决策（2026-08-12，#1 grill）：** 就绪定义取 **A**（上表）。Windows 侧与 WSL / `session-status` / `connection.md` 必须同义；不得保留“healthy = 仅 control”的并行语义。

### 会话模块
连接层中判定就绪、重建、查询与关闭 SSH 会话的权威。Data / Login 两侧同一契约。独占「何时再探」：`role_status` 一次观测；`is_role_healthy` 独占重试。`hpc.sh` 是调用它的 CLI adapter；建连交互（密码 + TOTP）仍由建连助手执行，但不对外暴露第二套就绪语义。日常连接编排在调用本模块 **之前** 处理路径 wait 与无提权修路，不属本模块。
_Avoid_: 在 PowerShell 再实现一套 ensure/ready；把 SSH 选项/probe 方言或传输重试并进本模块（方言属 SSH 控制核；payload 重试属日常连接编排）；会话库内部修 VPN/路由；在建连助手再写一份 probe 重试。

**决策（2026-08-13，#1 grill）：** 抽出独立会话库（实现落点 `hpc_session_lib.py`）。`hpc.sh` 变薄 wrapper。载荷必须先经该库 `ensure`。Windows 只留 DPAPI 与提权修路。

**决策（2026-08-15，日常连接编排）：** 路径 wait 与 payload retry 从 `hpc.sh` 迁到日常连接编排；会话模块仍只做就绪。

### 建连助手
会话模块在某一侧非 `healthy`、需要新建 ControlMaster 时拉起的程序（实现落点 `hpc_ssh_interactive.py`）。校园门户的 SSH 仍用 keyboard-interactive：会问门户密码和 TOTP。有凭据时由本程序**自动填入**（密码来自凭据模块，TOTP 码在提问当时生成），人不用打字。无 TOTP 种子时才在终端手输验证码。不是就绪权威：不跑 post-open probe，不判定 `healthy`。不保存凭据。ssh 退出 0 后可写 `host_ready` 计时（PTY 完成），就绪闸仍是会话模块。
_Avoid_: 把本程序理解成「每次连超算还要人输入密码」；把「interactive」当成第二套 `ensure-session`；让助手自己解密 DPAPI 或读 TOTP 种子（取出属凭据模块）；把助手并进 SSH 控制核；让助手再探一次充当就绪。

### 会话公开接缝
会话库独占就绪判定、ensure、status、close、open。载荷命令只经日常连接编排的 `ssh` / `put` / `get`（内部先 path-up 再 ensure 本次角色）。upload / download / run / quota / transfer-apply 不得直接 `ssh`/`scp`。doctor / session-status / watchdog 只消费会话库或 CLI `ensure-session`，不复制 probe。控制面 check/probe/exit 由 SSH 控制核执行；会话库对外仍不暴露它们。
_Avoid_: 在 action 里旁路调用 `ssh`；在会话库 / 建连助手 / bash 再写一份 probe。

**决策（2026-08-13，#1 grill）：** 公开接缝取 **A**（两层、禁止旁路）。

**决策（2026-08-13，#1 grill）：** 会话库测试取 **A**：stdlib `unittest` + 注入假 SSH，锁三态与 ensure 分支；不在单测连真集群。真机稳定性矩阵（含 VPN 热恢复）改走 WSL `ensure-session`，不作本模块回归门禁。

**决策（2026-08-13，#1 grill）：** ensure 范围取 **A**：CLI / watchdog 仍要两侧都 healthy；transport 只 ensure 本次角色。

**决策（2026-08-13，#1 grill）：** 网络与会话拆开（**A**）：会话库不管 banner/修路。

**决策（2026-08-15，日常连接编排）：** `ensure-session` / 载荷先经日常连接编排 path-up，再调会话库。

**决策（2026-08-15，第二轮浅 seam）：** 何时再探只留会话模块。建连助手不跑 post-open probe。

**决策（2026-08-13，#1 grill）：** 公开建连动词只留 WSL `ensure-session`。`connect` 在 `hpc.sh` 软拒绝并指向 `ensure-session`；残留入口不再接受会话 action 名。smoke / 稳定性矩阵经 `hpc.sh`。

**决策（2026-08-13，#1 grill）：** 消费者切流取 **A**：同一切片抽出会话库并切完 doctor / transport / Windows 委托与删除；不留 bash/Python 双 ready 过渡。watchdog 与 transfer-apply 保持现有调用方式（CLI / transport），内部改走新接缝。

### SSH 控制核
连接层中 OpenSSH **控制面**的权威：选项向量、ControlPath 身份（含配置中的 TCP 端口），以及执行 `-O check` / probe / `-O exit`（含 stale socket 路径）。返回控制面事实（control 是否在、probe 是否通过），由会话模块映射为就绪三态。不是 payload `ssh`/`scp`，也不是网络修复。PTY 建连仍留建连助手；建连后 probe 走本核。
_Avoid_: 输出 `healthy` / `stale` / `missing`；只交选项字符串而让三处各自起 ssh、各自解释 probe；把 transport 重试或 path-up 收进本核（那是日常连接编排）；把本核并进会话模块；在 bash 手写第二份 `SSH_OPTS`；每次载荷再起一次 Python 要 flags；把 ControlPath/socket 端口写死为 `:22`。

**决策（2026-08-13，#4 grill）：** 核 vs 会话取 **A**：独立薄核。会话模块继续独占就绪。

**决策（2026-08-15，日常连接编排）：** payload 执行与 retry 属日常连接编排的 payload adapter；核仍只交选项向量，不跑载荷。

**决策（2026-08-13，#4 grill）：** 核接缝取 **C**：控制面由核执行。会话库生产 backend 委托本核；核不输出就绪态。

**决策（2026-08-13，#4 grill）：** 载荷选项取 **A**：向核取一次选项向量后复用。不手写第二份；不每次 `ssh`/`scp` 再起 Python 要 flags；不把载荷执行搬进核。

**决策（2026-08-13，#4 grill）：** 控制核测试取 **A**：stdlib `unittest` + 注入假 OpenSSH（argv / stdout / rc），锁选项、probe 判定、check/exit、socket 路径。会话库测试仍用 FakeSshBackend、不经核。不连真集群。

**决策（2026-08-13，#4 grill）：** probe 通过取 **A**：`rc=0` 且 stdout 含 marker 与 hostname token。interactive 向此口径看齐，不用 stdout+stderr 拼文。

**决策（2026-08-13，#4 grill）：** TCP 端口取 **B**：核从配置纳入 `hpc_tcp_port`（`ssh -p` 与 ControlPath `%p` / stale socket 一致）。不在本切片加 `ConnectTimeout` / `BatchMode`。

### 网络路径
到 Data 与 Login 的校园网可达：SSH banner 可读即为路径通。banner 通 = TCP 连上且读到的 ident 以 `SSH-` 开头（TCP 连不上可短定为不通）。**两端**都通才算路径通。失败原因面向人（无校园路径、VPN 过期、需提权修路）。不是会话就绪，也不是 OpenSSH 控制面。改 Windows 路由表属修路实现，不属本模块。WSL 侧由本模块执行 banner；Windows 修路内环可用本机探测，但必须同一契约。
_Avoid_: 以 TCP:22 通充当路径通；把 banner 并进 `healthy`/`stale`/`missing`；把本模块并进会话模块或 SSH 控制核；把 wait 循环或 UAC 收进本模块（wait 与无提权修路属日常连接编排；UAC 仍是人跑提权修路）；在 WSL 改路由表；提权进程经 WSL 探 banner；Windows 内环另写一套通过谓词；把修路内部 Action 当作对人的失败态。

**决策（2026-08-13，#6 grill）：** 路径 vs 会话/核取 **A**：独立薄模块。会话继续独占就绪；控制核继续独占 OpenSSH 控制面；改路由仍 Windows。

**决策（2026-08-15，日常连接编排）：** wait 与无提权修路编排属日常连接编排，不进网络路径。

**决策（2026-08-13，#6 grill）：** 路径接缝取 **C**：模块在 WSL 侧执行 banner 并给出结构化失败原因。Windows 修路内环用同契约的本机探测；提权进程不经 WSL 探 banner。

**决策（2026-08-13，#6 grill）：** banner 通过取 **A**：ident 以 `SSH-` 开头。不以 `SSH-2.0-` 为谓词；不以 TCP:22 通为路径通。

**决策（2026-08-13，#6 grill）：** 路径范围取 **A**：日常连接编排的 path-up / `probe-network` / doctor / 修路成功都要求 Data 与 Login 两端 banner 通。载荷先过路径，再只 ensure 一侧会话。

**决策（2026-08-13，#6 grill）：** 失败分类取 **A**：对外三态 `no_campus_path` / `vpn_expired` / `needs_elevation`。校内 Anycast 且能无提权钉 `/32` 由 agent 修，不进人失败态。

**决策（2026-08-13，#6 grill）：** 网络路径测试取 **A**：stdlib `unittest` + 注入假 TCP/适配器事实，锁 `SSH-` 谓词、两端都通、三态夹具。不连真集群；不以稳定性矩阵为单测门禁；不经 `hpc.sh` 开第二套 CLI 缝。Windows 内环不另起 Pester。

**决策（2026-08-13，#6 grill）：** 消费者切流取 **A**：同切片切完 WSL doctor / `probe-network` / `ensure_network`；删除 bash 内联 banner 与分类。Windows 内环改同一 `SSH-` 契约；`probe-network` 委托 WSL；`repair-routes` / `repair-routes-elevated` 仍本机。不留双探测过渡。

### 网络路径失败原因
路径不通时给人看的原因：
- `no_campus_path` — 无校园路径（去开校园网 / Ivanti）
- `vpn_expired` — Ivanti 在但 banner 仍失败（重连校园 VPN）
- `needs_elevation` — 需 UAC 才能改 `/32`
_Avoid_: 把 Windows 修路内部 Action 当作对外原因；只报 unreachable 不分类。

### 日常连接编排
连接层中把校园网路径变成可用会话、并在载荷失败时做一次无提权修路再试的权威。独占 `--wait`（仅本次调用的首次 path-up）、无提权修路、以及 `ssh` / `put` / `get` 同一套 retry。`hpc.sh` 是调用它的 CLI adapter。会话模块仍独占就绪；SSH 控制核仍独占 OpenSSH 控制面；网络路径仍独占 banner 与失败三态；改路由与 UAC 仍 Windows。doctor、`probe-network`、人发起的 `repair-routes` / `repair-routes-elevated` 不属本模块。
_Avoid_: 把 wait 或 payload retry 留在 bash；在本模块做 banner 分类或就绪三态；自动拉起 UAC；grep 英文 stderr 当 elevation；ssh 与 scp 两套 WAIT 策略；把 doctor 收进本模块。

**决策（2026-08-15）：** 重开 ADR-0002 / ADR-0003 的 bash 落点，抽出 Python module（ADR-0005）。测试打在本模块 interface 上，注入假 repair adapter。`--wait` 只作用于首次 path-up；载荷失败再试永不 wait。elevation 是 repair adapter 的结构化事实。

### 凭据模块
连接层中取出与首次写入门户密码、TOTP 的权威。在 WSL 侧执行取出与人机写入：密码经 Windows DPAPI adapter（store / retrieve / is_configured 同一份）；TOTP 码在验证码提示出现时生成（含窗口边界等待）。crypto 与等待不是第二套公开 totp interface。会话模块决定何时建连；只有建连助手向本模块要门户密码明文和 TOTP 码。会话可用「密码是否已配置」做快失败，不取出口令。Windows 残留入口的 set/status/clear 走同一 adapter，不提供取密 CLI，也不是成员要学的存密码入口。doctor 只问配置是否有效，不拿明文。种子明文不对外。不经 `HPC_SSH_PASSWORD` / `HPC_SSH_OTP` 搬运。不是会话就绪，也不是 OpenSSH 控制面或网络路径。
_Avoid_: 把本模块并进会话模块或建连助手；本切片把建连、就绪或 UAC 收进本模块；在会话库或 bash 再写一份取出；公开 Windows get-password；把门户密码迁到 WSL；两边各留一套取出或两套 DPAPI 写入/解密；在 ssh 启动前预生成 TOTP 码；对外交出 TOTP 种子；会话模块读取或转发门户密码明文；用环境变量在进程间传密码；首次存密码要求人打开 `hpc_wsl.ps1`；另开 totp CLI 做窗口等待。

**决策（2026-08-13，架构审）：** 人机写入收进凭据模块：WSL **一步两次 CLI 提示**（门户密码、TOTP 种子），不进 argv、不经 agent 对话框、不弹 OTP 窗。DPAPI 存储不迁 WSL。残留 set/status/clear 改为内部 adapter。不重开「密码迁 WSL」或「凭据并进会话」。

**决策（2026-08-13，#5 grill）：** 凭据 vs 会话/助手取 **A**：独立薄模块。会话继续独占就绪；建连助手继续填 PTY；Windows 继续独占 DPAPI 写入。

**决策（2026-08-13，#5 grill）：** 凭据接缝取 **A**：模块在 WSL 取出。密码走 DPAPI adapter；TOTP 走本机种子。Windows 只留 set/status/clear。doctor 问模块配置状态，不拿明文。

**决策（2026-08-13，#5 grill）：** 模块对外取 **A**：提供门户密码，以及提示出现时生成 TOTP 码。不交出种子。不在 open 时预生成码。

**决策（2026-08-13，#5 grill）：** 明文可见范围取 **A**：只有建连助手向模块要门户密码。会话不取出口令；取消 `HPC_SSH_PASSWORD` / `HPC_SSH_OTP` 搬运。

**决策（2026-08-13，#5 grill）：** 凭据测试取 **A**：stdlib `unittest` + 注入假密码仓库与假种子/时钟。锁已配置/缺密、生码与窗口边界等待。会话单测不经本模块。不解密真 DPAPI；不以真机 ensure 为单测门禁；不另起 Pester。

**决策（2026-08-13，#5 grill）：** 消费者切流取 **A**：同切片切完会话（不再解密）、建连助手（只向模块要密码和 TOTP 码）、doctor（配置状态走模块）。删除 env 传密与 bash `Test-Path`。Windows set/status/clear 仍本机。不留第二套取出。

**决策（2026-08-15，架构深化）：** TOTP 窗口边界等待只留本模块；删除 totp 公开等待函数与 store/check CLI 转发。门户密码写入与残留 set/status/clear 走同一 DPAPI write adapter。

**决策（2026-08-15，第二轮浅 seam）：** 门户密码取出也走同一 DPAPI adapter，不再内联第二份解密。

### 门户密码
SSH 建连时填给校园门户的口令。由凭据模块取出，且仅建连助手在填写提示时获取。写入仍只在 Windows DPAPI。不是 TOTP。
_Avoid_: 把门户密码存进 WSL；在 WSL 重实现 DPAPI；把密码和 TOTP 种子当成同一种秘密或同一份文件；会话模块持有或转发明文；首次存密码要求人打开 `hpc_wsl.ps1`。

### TOTP 种子
生一次性验证码用的本地秘密。存在 WSL；由凭据模块确认有效并用来生码。种子本身不发给 SSH，也不交给会话或建连助手。
_Avoid_: 把种子当口令放进环境变量；把种子和门户密码合成一份存储；对外 API 返回种子字符串。

### TOTP 码
由种子派生的一次性验证码。只在 PTY 验证码提示出现时由凭据模块生成。
_Avoid_: 在启动 ssh 之前生成并传递；把码和门户密码一次性打包给会话。

### 集群配置 (`hpc_ai_config.v1`)
每集群一份 JSON：`configs/hpc_ai_config.<cluster>.json`（本地、gitignore）。仓库提交 `*.example.json` 无 PII 模板 + `schemas/hpc_ai_config.v1.json`。`load_config` 是唯一加载 interface，返回 mapping；嵌套 `hpc_endpoints` 不泄漏进 bash。`hpc.sh` 不是配置客户端：resolve 路径一次，再一次 dump 标量。Python 进程内 `from_mapping` 吃同一份 mapping。路径只认单仓根（`AI_HPC_ROOT`），禁止硬编码个人路径。Windows 修路仍本机读同一份已由 WSL 校验过的 JSON。

**决策（2026-08-15，第二轮浅 seam）：** 深化 `load_config`；删除日常入口的按 key 起进程与内联 IP Python。写 ADR-0007。
