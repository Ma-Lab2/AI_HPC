# 外仓接入契约

AI_HPC 只负责连接三个北大 HPC 集群（`wm1`、`wmsk1`、`wm2`）。求解器仓通过本契约调用连接层，不在 AI_HPC 内引用外仓路径。

## 调用

外仓 `config/hpc.toml`（不入库）解析出单仓根后：

```bash
"$ai_hpc_root/scripts/hpc.sh" --cluster wm2 --action ensure-session
```

```toml
ai_hpc_root = "/path/to/AI_HPC"
default_cluster = "wm2"
```

首次清单在共享连接层仓内完成：人告诉 agent 学号并写入集群配置；人在自己的 WSL 终端跑 `./scripts/hpc.sh --action store-credentials`（无 `--cluster`）；agent 代建说明书链接。详见仓根 `README.md`。

## Action

| Action | 用途 |
|--------|------|
| `ensure-session` | 探活 + 修路 + 建会话 |
| `session-status` | data/login：healthy / stale / missing |
| `probe-network` / `repair-routes` / `repair-routes-elevated` | 网络（提权修路经 WSL 入口发起，Windows 弹出 UAC） |
| `doctor` | 综合诊断 |
| `upload` / `download` / `run` | 薄传输原语（低层；推荐清单驱动 `transfer-apply`） |
| `transfer-apply` | 按 `hpc_transfer.toml` 批量上传/下载 |
| `quota` / `quota-json` | 存储配额 |
| `close-session` | 关闭 ControlMaster |
| `store-credentials` | 首次清单：一步存门户密码 + TOTP（无 `--cluster`） |

## 传输清单（hpc_transfer.v1）

- 权威 schema：`schemas/hpc_transfer.v1.json`
- 外仓算例根：`hpc_transfer.toml`；不含 cluster / Slurm / module
- 运行时：`transfer-apply` 校验清单 → 规划路径 → 经传输清单应用载荷（日常连接编排 `ssh` / `put` / `get`）；v1 拒绝 glob 模式与 `download_optional`

## 节点约定

| 节点 | 用途 |
|------|------|
| `*-data` | upload、download |
| `*-login` | 远端命令 |

## 验收

```bash
./scripts/hpc.sh --cluster wm2 --action doctor
./scripts/hpc.sh --cluster wm2 --action ensure-session
python3 scripts/validate_manifest.py --manifest schemas/hpc_transfer.v1.example.toml
./scripts/hpc.sh --cluster wm2 --action transfer-apply \
  --manifest schemas/hpc_transfer.v1.example.toml \
  --case-root . \
  --remote-root /lustre/home/USER/jobdir \
  --phase upload
```

## 后续

1. 多集群 smoke：wm1 / wmsk1
2. 外仓算例根放置 `hpc_transfer.toml`，经 `transfer-apply` 上传/下载
