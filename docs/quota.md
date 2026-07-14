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

```powershell
cd D:\code\AI_HPC
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action quota
.\scripts\hpc_wsl.ps1 -Cluster wmsk1 -Action quota-json
```

在 login 节点执行配置中的 `quota_tool`。需先有可用 SSH 会话；若无会话，先运行 `connect` 或按提示输入 OTP。连接说明见 [`connection.md`](connection.md)。

`quota-json` 由 `scripts/hpc_quota_lib.ps1` 解析 GPFS / Lustre 输出，stdout **仅** JSON，供 SMILEI `scripts/hpc/hpc_quota.py` 消费。

等价于：

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action run -RemoteCommand "/lustre/tools/quota"
```
