---
name: hpc
description: >-
  超算连接。工作面需要建连、传文件、远端命令、配额或交作业时触发，即使用户未说去连超算。
  本地改代码、画图、写论文不触发。
---

# 超算连接

日常在**工作面**完成。**共享连接层**只提供连接，不是工作面。

## 每次

1. **是否要超算。** 建连、传文件、远端命令、配额、交作业 → 要。只改本地代码、画图、写论文 → 停。完成：已判定要或不要。
2. **读外仓指针。** 打开工作面 `config/hpc.toml`（不入库），取 `ai_hpc_root`（单仓根的 WSL 路径）和 `default_cluster`。工作点名了集群就用点名的。没有该文件或没有 `ai_hpc_root` → [失败](#失败)。完成：已有单仓根路径和集群名。
3. **封装优先。** 在工作面里找覆盖本工作的薄封装（读指针、子进程调 `hpc.sh`）。找到 → 走封装。没有 → 下一步。完成：已走封装，或已确认工作面没有覆盖本工作的薄封装。
4. **直调 WSL 入口。** 只调 `"$ai_hpc_root/scripts/hpc.sh"`。直调前读 `$ai_hpc_root/docs/consumer_contract.md`，或无参跑 `hpc.sh` 看用法。本说明书不维护 action 名单。传输优先 `transfer-apply`（外仓 `hpc_transfer.toml`）。完成：命令已按契约发出，或已进入失败。

## 失败

用人话留在工作面，带人能做的下一步。对人说上表的人话，不贴 stderr。不要叫人打开共享连接层。

| 情况 | 对人说 | 人做 |
| --- | --- | --- |
| 无校园路径 | 现在到不了校园网 | 连校园网 / 打开 Ivanti |
| VPN 过期 | 校园 VPN 过期了 | 重连 Ivanti |
| 需提权修路 | 要改一次路由 | 跑 `"$ai_hpc_root/scripts/hpc.sh" --cluster <集群> --action repair-routes-elevated`，UAC 同意 |
| 缺首次清单 | 共享连接层还没做完首次配置（缺集群配置、凭据、或还不能无提示 `ensure-session`） | 人做完首次清单；不要代做，不要代填门户密码或 TOTP |
| 缺外仓指针 | 工作面还没指向共享连接层 | 在 `config/hpc.toml` 写 `ai_hpc_root`（WSL 路径）和 `default_cluster`，不要写 `ai_hpc_win_root` |

## 边界

会话根在工作面。打开共享连接层后 agent 会把它当工作区，科学和连接搅在一起；失败也用人话留在工作面。

建连和传输经 `hpc.sh`（或覆盖同一工作的薄封装），不经 `ssh`/`scp`。

Windows 修路经 `hpc.sh`（如 `repair-routes-elevated`），不经 `hpc_wsl.ps1`。

门户密码和 TOTP 只走已存的凭据模块。缺凭据按「缺首次清单」交给人，不经对话框收。

科学工作留在工作面，不在共享连接层做。
