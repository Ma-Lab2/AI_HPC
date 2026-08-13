# AI_HPC

北大 HPC 三集群（`wm1` / `wmsk1` / `wm2`）连接层：VPN/路由 → SSH 会话（密码 + TOTP）→ 传输 → 远端命令。

**WSL 原生入口（推荐）：** `scripts/hpc.sh`  
**Windows 残留入口：** `scripts/hpc_wsl.ps1`（内部 DPAPI 适配器；成员不学习此入口）

外仓接入见 [`docs/consumer_contract.md`](docs/consumer_contract.md)。连接细节见 [`docs/connection.md`](docs/connection.md)。集群配置见 [`docs/config.md`](docs/config.md)。

## 首次清单（快速开始）

前提：仓已在 WSL 文件系统上，且只有这一棵工作树。克隆在清单之前完成；不必三个集群都配齐。

在仓根依次完成下列六步，之后进入[日常零输入](#日常)。

### 1. 集群配置

从对应 `*.example.json` 复制出本地配置，填 `user`；模板占位 IP（如 wm2 的 `hpc_endpoints`）改成真实地址。至少配一个自己会用的集群。

```bash
cp configs/hpc_ai_config.wm2.example.json configs/hpc_ai_config.wm2.json
# 编辑 user / hpc_endpoints 后：
python3 scripts/validate_config.py configs/hpc_ai_config.wm2.json
```

**完成：** JSON 校验通过；文件不进 git。本步还不存密码、还不连 VPN。

### 2. 存凭据

在 WSL 终端一步存入门户密码与 TOTP 种子（秘密按校园门户一份，不带 `--cluster`）：

```bash
./scripts/hpc.sh --action store-credentials
```

两次 CLI 提示：先门户密码，再 TOTP 种子（base32 或 `otpauth://` URL）。门户密码仍落 Windows DPAPI；种子落 `~/.local/share/AI_HPC/totp_seed`。

**完成：** 两次提示都收下；之后建连不再问这两样。本步不要求 VPN 已连。禁止秘密进 argv、agent 对话框或 OTP 弹窗；不要打开 `hpc_wsl.ps1` 或另跑 `hpc_totp.py store`。

### 3. 校园 VPN（Ivanti）

在 **Windows** 上打开 Ivanti 并登录校园 VPN。

**完成：** 校园 VPN 已连通。本步不要求超算 banner 已通。VPN 过期后要人再连，不属日常零输入。

### 4. 一次 UAC 修路

在 WSL 发起提权修路；Windows 弹出 UAC 时同意一次。不要打开 `hpc_wsl.ps1`。

```bash
./scripts/hpc.sh --cluster wm2 --action repair-routes-elevated
```

（`wm2` 换成已配集群名。）提权进程从 `%LOCALAPPDATA%\AI_HPC\elevated_repair` 暂存跑，不经 UNC 读仓。

**完成：** UAC 已同意；该集群 Data 与 Login 的 SSH banner 通。随后：

```bash
./scripts/hpc.sh --cluster wm2 --action ensure-session
```

无提示成功（`session-status` 两侧 healthy）。这是连接层可进日常零输入的证明。

### 5. 外仓指针

在外仓本地配置（不入库）写上单仓根的 **WSL 路径**。按接入契约 I2，在 `config/hpc.toml`：

```toml
ai_hpc_root = "/home/…/AI_HPC"
default_cluster = "wm2"
```

不要写 `ai_hpc_win_root`。

**完成：** 外仓能解析到 WSL 仓根；该文件不进 git。还没有工作面的人，第一次打开工作面时做完这一条。

### 6. 用户级安装 Agent 说明书

把仓内技能目录链到用户级发现路径。不要把工作面根设成本仓，也不要把整份说明书写进 `AGENTS.md` / `CLAUDE.md`：

```bash
ln -s "$PWD/.agents/skills/hpc" ~/.agents/skills/hpc
```

所用 agent 若不扫 `~/.agents/skills/`，改链到该产品的用户级 `skills/`，或用其「从本地目录安装/链接」命令。

**完成：** 在工作面开一次会话，用 `/` 或产品技能列表能看见 `hpc` 技能。

## 日常

首次清单完成后，在工作面经外仓指针或薄封装调用；不必打开本仓。

```bash
./scripts/hpc.sh --cluster wm2 --action doctor
./scripts/hpc.sh --cluster wm2 --action ensure-session   # 零输入
./scripts/hpc.sh --cluster wm2 --action run --remote-command hostname
./scripts/hpc.sh --cluster wm2 --action quota-json
```

可选：`./scripts/install_watchdog.sh` 安装 24h 会话 watchdog（`sudo loginctl enable-linger "$USER"` 可登出后继续跑）。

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
| `ensure-session` | 探活 + 必要时修路由 + 建 ControlMaster（TOTP 自动） |
| `session-status` | data/login：healthy / stale / missing |
| `store-credentials` | 首次清单：一步存门户密码 + TOTP（无 `--cluster`） |
| `repair-routes` / `repair-routes-elevated` | 调 Windows 修 `/32`（后者 UAC，可持久化） |
| `doctor` | WSL / DNS / banner / 会话 / TOTP / DPAPI |
| `upload` / `download` / `run` / `quota` / `quota-json` | 传输与配额 |
| `transfer-apply` | 清单驱动批量传输（**仅** WSL `hpc.sh`） |
| `close-session` | 关闭 ControlMaster |

`set-password` 等仅存在于内部 `hpc_wsl.ps1` DPAPI 适配器；公开存凭据走 `store-credentials`。

## 目录

```text
configs/           hpc_ai_config.*.example.json（模板）；本地 *.json 见 docs/config.md
docs/              connection / consumer_contract / config / quota / 稳定性交接
docs/archive/      本仓归档指针（完整 WSL 方案在 pipeline/docs/archive）
schemas/           hpc_transfer.v1 · hpc_ai_config.v1
scripts/           hpc.sh（WSL）、hpc_wsl.ps1（Windows 内部）、hpc_session_lib.py、路由/TOTP；配额见 hpc_quota_lib.py；传输规划见 hpc_transfer_lib.py
scripts/systemd/   user timer 源文件（watchdog，可选）
.agents/skills/hpc/  Agent 说明书（须链到 ~/.agents/skills/hpc）
```

WSL 迁移已归档（2026-08-07）：见 sibling 仓 `pipeline/docs/archive/wsl_migration_20260807_archive.md`。
