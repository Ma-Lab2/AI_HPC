# 集群连接配置（hpc_ai_config.v1）

每集群一份本地 JSON：`configs/hpc_ai_config.<cluster>.json`。该文件含学号等个人信息，**不入库**；仓库只提交 `*.example.json` 模板。

## 首次设置

```bash
export AI_HPC_ROOT="${AI_HPC_ROOT:-$PWD}"
cd "$AI_HPC_ROOT"

cp configs/hpc_ai_config.wm2.example.json configs/hpc_ai_config.wm2.json
# 编辑 user；wm2 等需填 hpc_endpoints 时改 login_ip / data_ip

python3 scripts/validate_config.py configs/hpc_ai_config.wm2.json
```

对 `wm1` / `wmsk1` 重复上述步骤（换 cluster 名即可）。

## Schema

权威定义：`schemas/hpc_ai_config.v1.json`。加载与校验入口：`scripts/hpc_config_lib.py`（`load_config` / `resolve_config_path`）。

`hpc.sh` 在启动时 `resolve` + `validate`；`--config PATH` 可显式指定路径。

## 字段说明

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `cluster` | 是 | `wm1` / `wmsk1` / `wm2` |
| `user` | 是 | 北大 HPC 门户学号 |
| `login_host` / `data_host` | 是 | 官方主机名 |
| `quota_tool` | 是 | 集群 quota 可执行路径 |
| `hpc_endpoints` | 否 | DNS 失败时的 `/32` 路由回退 IP（wm2 常用） |
| `control_persist` | 否 | OpenSSH ControlPersist（默认 `24h`） |
| `data_probe_token` / `login_probe_token` | 否 | 远端探活 hostname 片段 |

## 路径环境变量

| 变量 | 用途 |
| --- | --- |
| `AI_HPC_ROOT` | WSL 仓根（外仓 / 文档推荐） |
| `AI_HPC_WIN_ROOT` | Windows 副本根（`hpc.sh` 调 `powershell.exe` 修路时） |

勿在脚本中硬编码 `/home/chr/...` 或 `D:\code\...`；以环境变量或脚本相对路径为准。
