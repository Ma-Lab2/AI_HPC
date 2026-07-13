# 连接、VPN 与 OTP

本文说明 `AI_HPC` 如何在 Windows + WSL 下连上北大 HPC（`wm1` / `wmsk1` / `wm2`），以及开/关 VPN 时系统如何自动选路。

## 实际链路

SSH **始终在 WSL 里执行**。Windows PowerShell 只负责编排、读本地密码、弹 OTP 窗口：

```text
hpc_wsl.ps1 / OTP 弹窗 (Windows)
  -> wsl.exe
    -> hpc_ssh_interactive.py (PTY，自动填门户密码)
      -> ssh ControlMaster (data + login 各一条)
```

| 组件 | 作用 |
| --- | --- |
| `scripts/hpc_wsl.ps1` | 入口：connect / upload / run 等 |
| `scripts/hpc_route_lib.ps1` | SSH banner 探测、主机路由修复 |
| `scripts/hpc_session_lib.ps1` | ControlMaster、remote probe、密码 DPAPI |
| `scripts/hpc_otp_session_window.ps1` | 可见 OTP 窗口（由 `hpc_otp_popup.bat` 启动） |

门户密码：`%LOCALAPPDATA%\AI_HPC\hpc_password.dpapi`（`set-password`）。  
端点 IP 缓存：`%LOCALAPPDATA%\AI_HPC\endpoints_<cluster>.json`。

## 就绪标准

| 层级 | 通过条件 |
| --- | --- |
| 网络路径 | data / login 都能读到 SSH banner（`SSH-2.0-...`），**不以 TCP:22 通为准** |
| SSH 会话 | 各 host：ControlMaster 存活 **且** remote probe（`echo` + `hostname` token）通过 |

部分 VPN（例如 Anycast）会出现 **TCP:22 通、SSH banner/kex 被 reset**。旧逻辑若只看 TCP，会误判「已可达」并跳过修路。

## VPN 与主机路由

目标：**开不开 VPN 都能连超算**；系统用 banner 探测后自动改 `/32` 主机路由。

| 场景 | 行为 |
| --- | --- |
| 校内 WLAN，无 VPN | 默认路径 banner 通即可 |
| 校内 WLAN + Anycast 等会 reset SSH 的 VPN | 清掉错误 `/32`，只钉校园网关（如 WLAN）的 `/32`，绕开该 VPN |
| 校外仅校园网 VPN | 无非 VPN 网关时走 VPN 候选；banner 通即可 |
| 校外校园网 VPN + Anycast | 仍以 banner 选通的路径；有校园侧网关时优先非 Anycast |

要点：

- 候选网关按**适配器名**区分 VPN（不再把所有 `10.x` 网关当成 VPN；校园 WLAN 常用 `10.x`）。
- 有非 VPN 网关时，**只**尝试非 VPN 的 `/32`，避免 WLAN + Anycast 双路由抢路。
- 写/删路由需要管理员时会弹 UAC；提权修路默认加**持久** `/32`。
- 探测使用静默 TcpClient + banner，**不用** `Test-NetConnection`（避免弹窗里刷 Waiting for response）。

## OTP 弹窗

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action connect
# 或会话失效时：
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action ensure-session
```

流程：

1. `Ensure-HpcNetworkPath`（可 UAC）直到 banner 通。
2. 若会话未就绪：弹出 OTP 窗口。
3. 自动填门户密码；你输入 **两次** OTP（先 data，再 login）。
4. 每个 host：SSH 成功后做一次快速 ControlMaster + probe 校验。
5. 两边都 ready 后**自动关窗**（无需再按 Enter）。

网络类失败（如 `Connection reset`）会先修路再有限次重试；文案区分「路径问题」与「OTP/probe 问题」。弹窗用户可见文案为 ASCII，减少中文控制台乱码。

## 常用诊断

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action session-status
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action probe-network
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action repair-routes
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action repair-routes-elevated   # UAC
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action doctor
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action close-session
```

| `session-status` | 含义 |
| --- | --- |
| `healthy` | control + probe 都 ok |
| `stale` | control 在、probe 失败 |
| `missing` | 无可用会话 |

`probe-network` 会打印 tcp / banner 与当前 `/32`、候选网关。若 banner 失败且提示需要管理员，运行 `repair-routes-elevated` 并批准 UAC。

## 验收

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action probe-network   # banner ok
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action connect         # OTP（若需要）
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action session-status  # 两侧 healthy
.\demos\connection_demo\validate.ps1 -Cluster wm2          # 端到端（含作业）
```
