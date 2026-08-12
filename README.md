# AI_HPC

北大 HPC 三集群（`wm1` / `wmsk1` / `wm2`）连接层：VPN/路由 → SSH 会话（密码 + TOTP）→ 传输 → 远端命令。

**权威路径（WSL）：** 设置 `AI_HPC_ROOT` 指向本仓（见下方快速开始）。  
**Windows 副本：** 设置 `AI_HPC_WIN_ROOT`（密码/修路脚本）；日常作业走 WSL `hpc.sh`。  
**WSL 原生入口（推荐）：** `scripts/hpc.sh`  
**Windows 入口（过渡）：** `scripts/hpc_wsl.ps1`（密码管理 / 提权修路）

外仓接入见 [`docs/consumer_contract.md`](docs/consumer_contract.md)。连接细节见 [`docs/connection.md`](docs/connection.md)。集群配置见 [`docs/config.md`](docs/config.md)。

## WSL 快速开始

```bash
export AI_HPC_ROOT="${AI_HPC_ROOT:-$PWD}"
cd "$AI_HPC_ROOT"

# 0) 本地集群配置（不入库；从模板复制）
cp configs/hpc_ai_config.wm2.example.json configs/hpc_ai_config.wm2.json
# 编辑 user / hpc_endpoints 后：
python3 scripts/validate_config.py configs/hpc_ai_config.wm2.json

# 1) 存 TOTP 种子（重绑后，base32 或 otpauth:// URL）
python3 scripts/hpc_totp.py store 'YOUR_BASE32_OR_OTPAUTH_URL'
# → ~/.local/share/AI_HPC/totp_seed (mode 600)

# 2) 一次 UAC：持久化 /32 主机路由（Windows 管理员）
export AI_HPC_WIN_ROOT='D:\path\to\AI_HPC'   # 你的 Windows 副本
powershell.exe -NoProfile -File "$AI_HPC_WIN_ROOT/scripts/hpc_wsl.ps1" \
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
cd $env:AI_HPC_WIN_ROOT   # 例如 D:\path\to\AI_HPC
.\scripts\hpc_wsl.ps1 -Action set-password
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action doctor
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action connect
```

## 传输原语

低层原语（单路径对）：

```bash
./scripts/hpc.sh --cluster wm2 --action upload \
  --local-path /path/local --remote-path /remote/path

./scripts/hpc.sh --cluster wm2 --action download \
  --remote-path /remote/path --local-path /path/local
```

推荐：外仓算例根的 `hpc_transfer.toml`（`hpc_transfer.v1`）经 `transfer-apply` 批量执行：

```bash
./scripts/hpc.sh --cluster wm2 --action transfer-apply \
  --manifest /path/to/case/hpc_transfer.toml \
  --case-root /path/to/case \
  --remote-root /lustre/home/USER/jobdir \
  --phase upload

# stage-keyed download_default 需 --stage
./scripts/hpc.sh --cluster wm2 --action transfer-apply \
  --manifest /path/to/case/hpc_transfer.toml \
  --remote-root /lustre/home/USER/jobdir \
  --phase download --stage test
```

```bash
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
| `transfer-apply` | 清单驱动批量传输（**仅** WSL `hpc.sh`） |
| `close-session` | 关闭 ControlMaster |
| `set-password` 等 | **仅** `hpc_wsl.ps1`（DPAPI） |

## 目录

```text
configs/           hpc_ai_config.*.example.json（模板）；本地 *.json 见 docs/config.md
docs/              connection / consumer_contract / config / quota / 稳定性交接
docs/archive/      本仓归档指针（完整 WSL 方案在 pipeline/docs/archive）
schemas/           hpc_transfer.v1 · hpc_ai_config.v1
scripts/           hpc.sh（WSL）、hpc_wsl.ps1（Windows）、会话/路由/TOTP；配额见 hpc_quota_lib.py；传输规划见 hpc_transfer_lib.py
scripts/systemd/   user timer 源文件
```

WSL 迁移已归档（2026-08-07）：见 sibling 仓 `pipeline/docs/archive/wsl_migration_20260807_archive.md`。
