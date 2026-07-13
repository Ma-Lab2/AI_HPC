# AI_HPC

本地 Windows 通过 WSL/OpenSSH 连接北大 HPC 三个独立集群（`wm1`、`wmsk1`、`wm2`）的连接层模块。

本仓库只管：**VPN/路由 → SSH 会话（密码 + OTP）→ 文件传输 → 远端命令执行**。不参与求解器作业管理；各项目仓库自行封装 Slurm 工作流。

外仓接入见 [`docs/consumer_contract.md`](docs/consumer_contract.md)。

## 链路

```text
PowerShell (编排 / OTP 弹窗) -> wsl.exe -> Linux ssh/scp -> HPC
```

| 节点 | 用途 |
| --- | --- |
| `*-data` | 上传、下载 |
| `*-login` | 远端执行命令（如 `sbatch`） |

门户密码用 Windows DPAPI 保存在 `%LOCALAPPDATA%\AI_HPC`；OTP 每次在弹窗中手动输入。  
**真正的 SSH 始终在 WSL 中**；弹窗只负责交互 OTP 与会话校验。

连接 / VPN / OTP 细节见 [`docs/connection.md`](docs/connection.md)。

## 首次准备

```powershell
cd D:\code\AI_HPC
.\scripts\hpc_wsl.ps1 -Action set-password
```

## 连接集群

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action doctor
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action connect
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action session-status
```

`connect` 会：

1. 用 **SSH banner** 探测 data/login（不以 TCP:22 通当作可连）。
2. 必要时修复 Windows `/32` 主机路由（可弹 UAC；校内优先钉校园网关，绕开会 reset SSH 的 VPN）。
3. 会话未就绪则弹出 OTP 窗口：自动填密码，你输入 data / login 各一次 OTP；两边 ready 后**自动关窗**。

开/关 VPN、校外校园网 VPN 等场景的选路说明见 [`docs/connection.md`](docs/connection.md)。

## 传输原语

```powershell
# 上传（默认 data 节点）
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action upload `
  -LocalPath "D:\local\file.txt" -RemotePath "/remote/path/file.txt"

# 下载
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action download `
  -RemotePath "/remote/path/output" -LocalPath "D:\local\output"

# 远端执行（默认 login 节点）
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action run `
  -RemoteCommand "hostname"

# 存储配额查询（login 节点，路径见 configs）
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action quota
```

除 `set-password` / `password-status` / `clear-password` 外，所有 action 需要 `-Cluster`。

存储用量说明见 [`docs/quota.md`](docs/quota.md)（请以 `quota` 工具为准，勿用 `du` 判断配额）。

## 连通性验收

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action probe-network
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action session-status
.\demos\connection_smoke\validate.ps1 -Cluster wm2
```

连接稳定性门禁（VPN / OTP）：

```powershell
.\tests\connection_stability\run_matrix.ps1 -Phase core -Cluster wm2
```

计划与交接见 [`docs/plan_connection_stability.md`](docs/plan_connection_stability.md)。

## 目录

```text
configs/           各集群连接配置（含 quota_tool）
docs/              connection.md、consumer_contract.md、硬化计划
schemas/           hpc_transfer.v1 传输清单契约（权威）
scripts/           hpc_wsl.ps1、会话/路由/OTP 辅助脚本
demos/connection_smoke/   纯连接 smoke（无 Slurm）
tests/connection_stability/  VPN/OTP 稳定性半自动测试
```

## 传输清单契约（hpc_transfer.v1）

各算例仓在算例根放置 `hpc_transfer.toml`，声明上传集与按阶段的默认/可选下载集。  
**本仓拥有 schema**；求解器仓可 vendoring `schemas/hpc_transfer.v1.json`。  
清单**不含** cluster / Slurm / module（那些属于外仓配置与算例脚本）。

```powershell
# 校验算例清单
.\scripts\validate-manifest.ps1 -ManifestPath D:\path\to\case\hpc_transfer.toml
```

| 文件 | 作用 |
| --- | --- |
| [`schemas/hpc_transfer.v1.json`](schemas/hpc_transfer.v1.json) | JSON Schema（权威） |
| [`schemas/hpc_transfer.v1.example.toml`](schemas/hpc_transfer.v1.example.toml) | 示例清单 |

## 常用 action

| Action | 说明 |
| --- | --- |
| `connect` | banner 探测 + 修路 + OTP 建会话 |
| `ensure-session` | 会话不可用则弹 OTP |
| `session-status` | data/login：healthy / stale / missing |
| `probe-network` | 打印 tcp/banner 与路由候选 |
| `repair-routes` / `repair-routes-elevated` | 修 `/32`（后者 UAC，默认持久化） |
| `doctor` | WSL / DNS / 网络综合诊断 |
| `upload` / `download` / `run` | 薄传输原语 |
| `quota` | 查询 HOME 存储配额（login 节点） |
| `close-session` | 关闭 ControlMaster 会话 |
| `set-password` / `password-status` / `clear-password` | DPAPI 门户密码 |
