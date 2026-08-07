# AI_HPC

北大 HPC 三集群（`wm1` / `wmsk1` / `wm2`）连接层：VPN/路由 → SSH 会话（密码 + TOTP）→ 传输 → 远端命令。

**权威路径（WSL）：** `/home/chr/HPC/AI_HPC`  
**Windows 副本：** `D:\code\AI_HPC` 只读冻结（密码/修路脚本仍可从该副本调用）。  
**WSL 原生入口（推荐）：** `scripts/hpc.sh`  
**Windows 入口（过渡）：** `scripts/hpc_wsl.ps1`（密码管理 / 提权修路）

外仓接入见 [`docs/consumer_contract.md`](docs/consumer_contract.md)。连接细节见 [`docs/connection.md`](docs/connection.md)。

## WSL 快速开始

```bash
cd /home/chr/HPC/AI_HPC

# 1) 存 TOTP 种子（重绑后，base32 或 otpauth:// URL）
python3 scripts/hpc_totp.py store 'YOUR_BASE32_OR_OTPAUTH_URL'
# → ~/.local/share/AI_HPC/totp_seed (mode 600)

# 2) 一次 UAC：持久化 /32 主机路由（Windows 管理员；副本只读仍可执行）
powershell.exe -NoProfile -File 'D:\code\AI_HPC\scripts\hpc_wsl.ps1' \
  -Cluster wm2 -Action repair-routes-elevated

# 3) 日常
./scripts/hpc.sh --cluster wm2 --action doctor
./scripts/hpc.sh --cluster wm2 --action ensure-session   # 零输入（有种子时）
./scripts/hpc.sh --cluster wm2 --action run --remote-command hostname
./scripts/hpc.sh --cluster wm2 --action quota-json

# 4) 24h watchdog
./scripts/install_watchdog.sh
# linger（登出后 timer 仍跑）：sudo loginctl enable-linger "$USER"
```

密码仍用 Windows DPAPI（`%LOCALAPPDATA%\AI_HPC\hpc_password.dpapi`）；建会话时经 `powershell.exe` 解密。修路由仍走 Windows `hpc_route_lib.ps1`。VPN 留在 Windows（设计如此，非未完成迁移）。

## Windows 入口（过渡）

仅用于密码 CRUD / 提权修路；日常作业勿再从 Windows 仓提交。

```powershell
cd D:\code\AI_HPC
.\scripts\hpc_wsl.ps1 -Action set-password
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action doctor
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action connect
```

## 传输原语

```bash
./scripts/hpc.sh --cluster wm2 --action upload \
  --local-path /path/local --remote-path /remote/path

./scripts/hpc.sh --cluster wm2 --action download \
  --remote-path /remote/path --local-path /path/local

./scripts/hpc.sh --cluster wm2 --action run --remote-command 'sbatch run.sh'
./scripts/hpc.sh --cluster wm2 --action quota
```

## 常用 action

| Action | 说明 |
| --- | --- |
| `ensure-session` / `connect` | 探活 + 必要时修路由 + 建 ControlMaster（TOTP 自动） |
| `session-status` | data/login：healthy / stale / missing |
| `repair-routes` / `repair-routes-elevated` | 调 Windows 修 `/32`（后者 UAC，可持久化） |
| `doctor` | WSL / DNS / banner / 会话 / TOTP / DPAPI |
| `upload` / `download` / `run` / `quota` / `quota-json` | 传输与配额 |
| `close-session` | 关闭 ControlMaster |
| `set-password` 等 | **仅** `hpc_wsl.ps1`（DPAPI） |

## 目录

```text
configs/           各集群连接配置（含 quota_tool）
docs/              connection / consumer_contract / quota / 稳定性交接
docs/archive/      本仓归档指针（完整 WSL 方案在 pipeline/docs/archive）
schemas/           hpc_transfer.v1
scripts/           hpc.sh（WSL）、hpc_wsl.ps1（Windows）、会话/路由/TOTP/quota
scripts/systemd/   user timer 源文件
```

WSL 迁移已归档（2026-08-07）：见 sibling 仓 `/home/chr/HPC/pipeline/docs/archive/wsl_migration_20260807_archive.md` 与 `docs/plan_ai_hpc_wsl_migration_20260807.md`。
