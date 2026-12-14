# 外仓接入契约

AI_HPC 只负责连接三个北大 HPC 集群（`wm1`、`wmsk1`、`wm2`）。求解器仓通过本契约调用连接层，外仓的算例路径与个人配置由调用方保存。

## 调用

`scripts/hpc.sh` 是外仓调用共享连接层的**唯一公开接口**；外仓不直接调用 `scripts/validate_manifest.py` 或其他内部 `scripts/*.py`。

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
| `manifest-validate` | 校验 `hpc_transfer.toml` 是否符合 `hpc_transfer.v1`（无需 `--cluster`） |
| `upload` / `download` / `run` | 薄传输原语（低层；推荐清单驱动 `transfer-apply`） |
| `transfer-apply` | 按 `hpc_transfer.toml` 批量上传/下载 |
| `quota` / `quota-json` | 存储配额（`quota-json` stdout 仅输出合法 JSON） |
| `close-session` | 关闭 ControlMaster |
| `store-credentials` | 首次清单：一步存门户密码 + TOTP（无 `--cluster`） |

## 关键接口契约

### `manifest-validate`

```bash
"$ai_hpc_root/scripts/hpc.sh" --action manifest-validate --manifest <path/to/hpc_transfer.toml> [--schema <path>]
# 等价子命令形式：
"$ai_hpc_root/scripts/hpc.sh" manifest-validate [--manifest] <path/to/hpc_transfer.toml> [--schema <path>]
```

- 无需 `--cluster`（若调用方传入 `--cluster` 也会忽略而不报错）。
- `--schema` 可选，默认使用 `$ai_hpc_root/schemas/hpc_transfer.v1.json`。
- 退出码与输出：
  - `0`：清单合法；stdout 输出 `OK: <resolved_path>` 与摘要。
  - `1`：结构/schema 校验失败（或缺少 `--manifest`）；stderr 输出 `INVALID:` 与错误列表（或 `ERROR:`）。
  - `2`：清单/schema 文件不存在或 TOML 语法解析失败；stderr 输出 `ERROR:`。

### `quota-json`

```bash
"$ai_hpc_root/scripts/hpc.sh" --cluster <wm1|wmsk1|wm2> --action quota-json [--wait]
```

- **stdout 始终且仅输出单个合法 JSON 对象**；编排日志、网络失败分类与远端 stderr 诊断均输出到 **stderr**（不吞错误、不污染 stdout）。
- 退出码与 JSON 形态：
  - `0`（`status == "ok"`）：
    `{"status": "ok", "cluster", "query_command", "format": "lustre"|"gpfs", "filesystem", "used_bytes", "limit_bytes", "free_bytes", "used_human", "limit_human", "free_human", "used_percent"}`
  - `1`（`status == "failed"`，远端命令或编排失败）：
    `{"status": "failed", "cluster", "query_command", "error"}`
  - `1`（`status == "parse_failed"`，远端返回 0 但格式不可解析）：
    `{"status": "parse_failed", "cluster", "query_command", "raw_output"}`

### `transfer-apply`

```bash
"$ai_hpc_root/scripts/hpc.sh" --cluster <wm1|wmsk1|wm2> --action transfer-apply \
  --manifest <path/to/hpc_transfer.toml> \
  --remote-root <remote_posix_dir> \
  [--case-root <local_root_dir>] \
  [--phase upload|download] \
  [--stage <stage_name>] \
  [--host-role Data|Login] \
  [--wait]
```

- `--case-root` 默认为 `--manifest` 所在目录；外仓可传入已渲染的暂存目录树（upload）或本地后处理目录（download），实现与清单所在目录解耦的 staged tree 传输。
- `--phase upload`（默认）执行 `upload` 列表；拒绝 `remote` 含 glob。
- `--phase download` 执行 `download_default`（当 `download_default` 为按阶段映射时必须传 `--stage`；`download_optional` 不在默认拉取范围内）：
  - 支持 `remote` 含 POSIX glob（`*` / `?` / `[...]`），应用阶段在远端展开匹配项并逐项下载（单匹配 + 显式文件名目标则写入该文件；多匹配则写入其父目录；目录目标则写入该目录；零匹配返回非零错误）。
  - 拒绝 `local` 目标路径含 glob。
  - 文件/目录判定仅检查叶子名与末尾 `/`，不受含点号父目录（如 `1PW_3.5um`）干扰。
- 退出码：`0` 表示全部条目传输成功；非零（`1` 或远端/scp 返回码）表示清单校验、规划、零匹配、网络或传输失败，诊断输出在 stderr。

## 计算产物回收

生成、下载或保留计算产物前，调用方先按[计算数据保留规则](../../pipeline/docs/data-retention.md)确定文件范围。在超算提取精简结果后，将所需的小结果写入传输清单。需要本地保存计算大文件时，先取得用户针对文件范围与用途的特别批准。

`download` 与 `transfer-apply` 执行调用方给出的传输范围。命令成功、清单校验通过和已有下载项都只表示技术条件满足。调用方负责核对本次回收授权及产物的远端来源。

## 传输清单（hpc_transfer.v1）

- 权威 schema：`schemas/hpc_transfer.v1.json`
- 外仓算例根：`hpc_transfer.toml`；不含 cluster / Slurm / module
- 运行时：`manifest-validate` 校验清单；`transfer-apply` 校验清单 → 规划路径 → 经传输清单应用载荷（日常连接编排 `ssh` / `put` / `get`）；支持下载 `remote` glob 展开与 `--case-root` 暂存目录，`download_optional` 不随默认拉取执行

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
./scripts/hpc.sh --action manifest-validate --manifest schemas/hpc_transfer.v1.example.toml
./scripts/hpc.sh --cluster wm2 --action transfer-apply \
  --manifest schemas/hpc_transfer.v1.example.toml \
  --case-root . \
  --remote-root /lustre/home/USER/jobdir \
  --phase upload
```
