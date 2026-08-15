# AI_HPC

本仓是小组的**共享连接层**：到北大 HPC 三集群（`wm1` / `wmsk1` / `wm2`）的连接。**不是工作面**。算例、求解、日常 agent 会话都在你自己的工作面里做；不要把本仓当成日常打开的 Cursor / agent 主根。

组员 clone 的发布落点是组织仓 [`Ma-Lab2/AI_HPC`](https://github.com/Ma-Lab2/AI_HPC)（Public），不是作者个人私有远端。克隆在清单之前：仓已在 WSL 文件系统上，并且只维护这一棵工作树。

人做完下面的首次清单之后，工作面经外仓指针找到本仓，再由薄封装或用户级 `hpc` 说明书调用 `scripts/hpc.sh`。日常怎么建连、传文件、交作业见那份说明书和 [消费者契约](docs/consumer_contract.md)；本页不抄第二份，也不维护 action 表。

## 首次清单

前提：仓已在 WSL 文件系统上，且只有这一棵工作树。克隆在清单之前完成；不必三个集群都配齐。

在仓根依次完成下列六步，之后进入日常零输入。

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

所用 agent 若不扫 `~/.agents/skills/`，改链到该产品的用户级 `skills/`，或用其「从本地目录安装/链接」命令：

| 产品 | 非默认发现路径时怎么链 |
| --- | --- |
| Cursor | `~/.cursor/skills/hpc` |
| Claude Code | `~/.claude/skills/hpc`（跟随 symlink） |
| Copilot | `~/.copilot/skills/hpc`，或 CLI `/skills add` 本仓技能目录 |
| Gemini CLI | `gemini skills install "$PWD/.agents/skills/hpc" --scope user` 或 `/skills link --scope user` |

**完成：** 在工作面开一次会话，用 `/` 或产品技能列表能看见 `hpc` 技能。

清单完成后，日常在工作面，不必打开本仓。
