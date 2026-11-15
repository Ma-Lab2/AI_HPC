# AI_HPC

为 Windows + WSL 工作面提供北大 HPC 三集群（`wm1`、`wmsk1`、`wm2`）的连接、传输与远端命令。成员各自克隆一棵 WSL 工作树，算例与科学工作由调用它的工作仓库维护。

## 开始使用

从 [Ma-Lab2/AI_HPC](https://github.com/Ma-Lab2/AI_HPC) 克隆到 WSL 文件系统。工作仓库也优先放在 WSL，减少跨 Windows 文件系统读写。图和文件可直接从 Windows 打开。

### 首次清单

首次打开本仓时，按[首次配置](docs/setup.md)完成集群配置、凭据保存、用户级技能链接和外仓指针。日常在工作仓库调用连接层。

## 按任务阅读

| 任务 | 入口 |
| --- | --- |
| 建连、传输、远端命令或配额 | [hpc 技能](.agents/skills/hpc/SKILL.md) |
| 接入工作仓库、配置传输清单 | [外仓接入契约](docs/consumer_contract.md) |
| 生成、回收或保留计算产物 | [计算数据保留规则](../pipeline/docs/data-retention.md) |
| 修改集群连接配置 | [配置说明](docs/config.md) |
| 排查连接、VPN 或 OTP | [连接说明](docs/connection.md) |
| 查询集群存储用量 | [配额说明](docs/quota.md) |
| 修改连接层模块 | [术语](CONTEXT.md)、[架构决策](docs/adr/)及技能中的模块阅读步骤 |

## 连接原理

SSH 使用门户密码与 TOTP 的 keyboard-interactive 登录，由 WSL 发起。密码保存在 Windows DPAPI，TOTP 种子保存在 WSL。建连助手从凭据模块取用并自动填答。

校园 VPN 运行在 Windows。WSL 经 Windows NAT 出站，路径失败且需要提权修路时，再通过系统 UAC 授权修复。
