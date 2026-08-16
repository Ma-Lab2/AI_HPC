# AI_HPC

## 目的

按[北大 HPC 快速入门](https://hpc.pku.edu.cn/ug/guide/quickstart/)，Linux 和 macOS 用系统自带终端 `ssh` 即可登录集群，而Windows 官方走 Xshell，本机没有同等的 SSH 工作流，本地 agent 也就没法直接控超算。

本仓通过 Windows 的 WSL 发 SSH，让 Windows 上的 agent 建连、传文件、交作业。为了保持独立，本仓只做连接（`wm1` / `wmsk1` / `wm2`）。

## 方法建议

工作仓库如果放在 Windows 盘，每次读写都要在 Windows 和 WSL 之间中转，会明显变慢。超算相关的仓库建议全部放进 WSL 文件系统（例如 `~/...`），不要放在 `/mnt/c/...`。

WSL2 可以很好地可视化：在 Windows 里直接打开 WSL 中的文件和图即可，不必把仓库拷回 Windows（关于 WSL 的路径正确布置、使用和可视化都可以问 AI，可以让 AI 配置 WSL ）。

## 使用

从 [Ma-Lab2/AI_HPC](https://github.com/Ma-Lab2/AI_HPC) clone 到 **WSL** 后打开一次，让 agent 按下面的首次清单做完配置。人必须亲手做的只有：告诉 agent 学号，以及在自己的 WSL 终端里存一次门户密码和 TOTP 种子。

之后日常只打开工作仓库，需要连超算时直接让 agent 做。

具体命令交给 agent 读仓内文档即可：`.agents/skills/hpc/`、[接入契约](docs/consumer_contract.md)、[集群配置](docs/config.md)、[连接说明](docs/connection.md)。

## 首次清单

仓已在 WSL 文件系统上。不要把工作面根设成本仓。不要用 Cursor 弹窗收密码或种子。

### 1. 集群配置

人告诉 agent 学号（会出现在登录名里，不是 `wm1` / `wmsk1` / `wm2` 这种集群名）。Agent 从模板复制本地配置、写入学号；wm2 的 `hpc_endpoints` 由本机解析主机名后写入，不要留下模板里的占位 IP。至少一个自己会用的集群。

```bash
cp configs/hpc_ai_config.wm2.example.json configs/hpc_ai_config.wm2.json
python3 scripts/validate_config.py configs/hpc_ai_config.wm2.json
```

该 JSON 不进 git。模板原样通过校验不算这一步完成。

### 2. 存凭据

Agent 只给出命令。人到自己的交互式 WSL 终端运行（不带 `--cluster`），不要把密码或种子打进对话：

```bash
./scripts/hpc.sh --action store-credentials
```

两次提示：先门户密码，再 TOTP 种子。种子是手机端 FreeOTP+（或同类 authenticator）里该账户的**金钥**（base32 或 `otpauth://`），不是屏幕上滚动的 6 位验证码。

### 3. Agent 说明书

Agent 代建用户级链接，人不用抄。所用产品若不扫公约路径，再改链到该产品的用户级 `skills/`：

```bash
ln -s <单仓根>/.agents/skills/hpc ~/.agents/skills/hpc
```

默认处在校园网。配置和凭据就绪后：

```bash
./scripts/hpc.sh --cluster wm2 --action ensure-session
```

无提示、两侧 healthy 即进入日常零输入。

### 按需：校园 VPN（Ivanti）

默认使用环境是校园网，不必先开 VPN。只有路径失败为无校园路径或 VPN 过期时，再在 Windows 上打开 Ivanti。

### 按需：UAC 修路

只有失败原因是需提权修路时，才跑下面命令，并在 Windows 系统 UAC 上同意一次。不要 Cursor 弹窗。

```bash
./scripts/hpc.sh --cluster wm2 --action repair-routes-elevated
```

### 外仓指针

还没有工作面就跳过。第一次打开工作面时，agent 写入 `config/hpc.toml`（不入库），人不必手抄路径：

```toml
ai_hpc_root = "/path/to/AI_HPC"
default_cluster = "wm2"
```

不要写 `ai_hpc_win_root`。

## 原理

北大 HPC 的 SSH 是 keyboard-interactive（门户密码 + OTP）。Linux / mac 终端可以直接走这条链路；Windows 上用 WSL 当 Linux 环境来发 SSH。

校园 VPN 仍在 Windows。WSL 出站走 Windows NAT；部分 VPN 下要给集群地址钉主机路由，所以路径不通且需提权时才会要一次 UAC 修路。门户密码存在 Windows DPAPI，TOTP 种子存在 WSL 本机；之后建连由本仓自动填答。

工作仓库用本地指针找到本仓，再调用 `scripts/hpc.sh`。agent 读到用户级 `hpc` 技能后，即可在工作仓库里完成建连、传输和交作业，而不用打开本仓。
