# 存储用量查询

## 以 quota 工具为准

并行文件系统的文件区块与操作系统统计方式存在差异。用 `du -h --max-depth=0 ./` 查看 HOME 目录用量时，结果常与 `quota` 工具不一致，有时偏差较大。

**请以各集群官方 `quota` 工具输出为准**，不要用 `du` 作为配额判断依据。

## 本仓库三集群

| 集群 ID | 系统名称 | quota 工具路径 |
| --- | --- | --- |
| `wm1` | 未名一号 | `/gpfs/share/tools/quota` |
| `wmsk1` | 生科一号 | `/gpfs/share/tools/quota` |
| `wm2` | 未名二号 | `/lustre/tools/quota` |

路径写在 `configs/hpc_ai_config.<cluster>.json` 的 `quota_tool` 字段。

## 用法

```bash
# WSL（推荐）
./scripts/hpc.sh --cluster wm2 --action quota
./scripts/hpc.sh --cluster wm2 --action quota-json
```

```powershell
# Windows（过渡）
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action quota
.\scripts\hpc_wsl.ps1 -Cluster wmsk1 -Action quota-json
```

在 login 节点执行配置中的 `quota_tool`。需先有可用 SSH 会话（`ensure-session`）。连接说明见 [`connection.md`](connection.md)。

`quota-json` 由 `scripts/hpc_quota_lib.py`（WSL）或 `hpc_quota_lib.ps1`（Windows）解析，schema 一致；stdout **仅** JSON，供外仓 preflight 消费。

等价于：

```bash
./scripts/hpc.sh --cluster wm2 --action run --remote-command /lustre/tools/quota
```
