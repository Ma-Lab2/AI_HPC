# 连接、VPN 与 OTP

本文说明如何连上北大 HPC（`wm1` / `wmsk1` / `wm2`），以及开/关 VPN 时如何保持可达。

**现行入口（WSL）：** `scripts/hpc.sh`  
**Windows 残留入口：** `scripts/hpc_wsl.ps1`（内部 DPAPI 适配器；公开修路走 `hpc.sh`）

---

## 实际链路（WSL 原生）

```text
hpc.sh (WSL)
  ├── hpc_network_path_lib.py（banner 探活；失败才 powershell → hpc_route_lib.ps1 修 /32）
  ├── hpc_ssh_kernel.py（控制面选项 / check / probe / exit）
  ├── hpc_session_lib.py（就绪 / ensure / status / close 唯一权威）
  ├── hpc_credentials_lib.py（门户密码取出 / TOTP 生码 / 配置状态）
  └── 重建：hpc_ssh_interactive.py（keyboard-interactive 自动填答；凭据来自凭据模块）
```

VPN 留在 Windows；NAT 下 Windows `/32` 主机路由对 WSL 出站同等生效。  
systemd user timer（`install_watchdog.sh`）每 5min `ensure-session`；需 `loginctl enable-linger`。

| 组件 | 作用 |
| --- | --- |
| `scripts/hpc.sh` | WSL 入口 |
| `scripts/hpc_network_path_lib.py` | 网络路径：SSH banner 探活与失败分类 |
| `scripts/hpc_credentials_lib.py` | 凭据：门户密码取出、TOTP 生码、配置状态 |
| `scripts/hpc_totp.py` | TOTP 种子写入 CLI（内部委托凭据模块） |
| `scripts/hpc_ssh_kernel.py` | SSH 控制面：选项向量、check/probe/exit |
| `scripts/hpc_session_lib.py` | 会话就绪 / ensure / status / close |
| `scripts/hpc_ssh_interactive.py` | PTY：keyboard-interactive 自动填答（凭据模块提供密码与 TOTP 码） |
| `scripts/hpc_route_lib.ps1` | Windows 侧 banner / 修路由（偶发） |
| `scripts/hpc_wsl.ps1` | Windows 内部：DPAPI 密码写入、提权修路（由 `hpc.sh` 调用） |

门户密码：`%LOCALAPPDATA%\AI_HPC\hpc_password.dpapi`  
TOTP 种子：`~/.local/share/AI_HPC/totp_seed`（mode 600）

---

## 就绪标准

| 层级 | 通过条件 |
| --- | --- |
| 网络路径 | data / login 都能读到 SSH banner（ident 以 `SSH-` 开头；**不以 TCP:22 通为准**） |
| SSH 会话 | ControlMaster 存活 **且** remote probe（`echo` + `hostname` token）通过；probe 通过 = ssh 退出 0 **且 stdout**（不含 stderr）同时含 marker 与 hostname token |

部分 VPN（如 Anycast）会出现 TCP:22 通、banner/kex 被 reset → 用校园网关 `/32` 绕开。

---

## VPN 与主机路由

目标：开不开外网 VPN 都能连超算；已建立连接不因开关 Anycast 而断。

| 场景 | 行为 |
| --- | --- |
| 校内 WLAN，无 VPN | 默认路径 banner 通即可 |
| 校内 + Anycast | `/32` 钉校园网关（PersistentStore）；已有 TCP 出口不变 |
| 校外仅 Ivanti | `no_campus_path` — 提示开 Ivanti；`--wait` 可重试 |
| Ivanti 在但 banner 失败 | `vpn_expired` — VPN 会话可能过期 |
| 需 UAC 钉 `/32` | `needs_elevation` — 运行 `repair-routes-elevated` |

写/删路由需管理员时走 `repair-routes-elevated`（UAC）；提权默认持久 `/32`。UAC 前把 helper、`hpc_route_lib.ps1` 与当前集群配置拷到 `%LOCALAPPDATA%\AI_HPC\elevated_repair`；提权进程只读该暂存，不经 UNC 读 WSL 仓。

---

## 建会话（WSL）

```bash
./scripts/hpc.sh --cluster wm2 --action ensure-session
./scripts/hpc.sh --cluster wm2 --action session-status
```

有 TOTP 种子且门户密码已配置时零输入（data + login 各由建连助手自动应答 keyboard-interactive）。无种子则交互手输 OTP。

---

## 常用诊断

```bash
./scripts/hpc.sh --cluster wm2 --action session-status
./scripts/hpc.sh --cluster wm2 --action probe-network
./scripts/hpc.sh --cluster wm2 --action repair-routes
./scripts/hpc.sh --cluster wm2 --action repair-routes-elevated
./scripts/hpc.sh --cluster wm2 --action doctor
./scripts/hpc.sh --cluster wm2 --action close-session
```

| `session-status` | 含义 |
| --- | --- |
| `healthy` | control + probe ok |
| `stale` | control 在、probe 失败 |
| `missing` | 无可用会话 |

---

## 验收（现行）

```bash
./scripts/hpc.sh --cluster wm2 --action doctor
./scripts/hpc.sh --cluster wm2 --action ensure-session
./scripts/hpc.sh --cluster wm2 --action run --remote-command hostname
./scripts/hpc.sh --cluster wm2 --action run --host-role Data --remote-command hostname
```

Windows 残留入口仅保留内部 DPAPI 密码写入与提权修路；日常会话、传输与配额均经 WSL `hpc.sh`。稳定性矩阵见 [`plan_connection_stability.md`](plan_connection_stability.md)。
