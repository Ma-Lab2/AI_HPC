# 外仓接入契约

AI_HPC 只负责连接三个北大 HPC 集群（`wm1`、`wmsk1`、`wm2`）。求解器仓通过本契约调用连接层，外仓的算例路径与个人配置由调用方保存。

## 调用

外仓 `config/hpc.toml`（不入库）解析出单仓根后：

```bash
"$ai_hpc_root/scripts/hpc.sh" --cluster wm2 --action ensure-session
```

```toml
ai_hpc_root = "/path/to/AI_HPC"
default_cluster = "wm2"
```

首次接入先完成[首次配置](setup.md)。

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

## 计算产物回收

生成、下载或保留计算产物前，调用方先按[计算数据保留规则](../../pipeline/docs/data-retention.md)确定文件范围。在超算提取精简结果后，将所需的小结果写入传输清单。需要本地保存计算大文件时，先取得用户针对文件范围与用途的特别批准。

`download` 与 `transfer-apply` 执行调用方给出的传输范围。命令成功、清单校验通过和已有下载项都只表示技术条件满足。调用方负责核对本次回收授权及产物的远端来源。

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

原后续项中的 wm1 / wmsk1 多集群 smoke 仍待实际验收。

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
