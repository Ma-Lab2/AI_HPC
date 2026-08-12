# 外仓接入契约

> **交接文档**：只维护「现状」与「后续」；契约正文与已验收项见文末归档。

---

## 现状

| 项 | 状态 |
|----|------|
| 契约（I1+I2）+ `hpc_transfer.v1` | **已交付**（含 `transfer-apply`） |
| Windows 连接层集成（三集群门禁） | **已落地** — 2026-07-14 |
| WSL 原生入口 `hpc.sh` | **已落地** — 2026-08-07；pipeline `invoke_ai_hpc` 非 win32 走此路径 |
| connection / TOTP / Anycast 门禁（wm2） | **已通过** — 2026-08-07 |

**推荐调用（WSL）：**

```bash
export AI_HPC_ROOT=/path/to/AI_HPC
"$AI_HPC_ROOT/scripts/hpc.sh" --cluster wm2 --action ensure-session
```

密码管理仍用 Windows：`hpc_wsl.ps1 -Action set-password`（需 `AI_HPC_WIN_ROOT`）。

---

## 后续（可选）

1. 多集群 smoke：wm1 / wmsk1
2. 外仓算例根放置 `hpc_transfer.toml`，`validate_manifest.py` / `validate-manifest.ps1` 校验；上传/下载经 `transfer-apply`
3. SMILEI/FLASH 的 `common.py` 在各仓迁 WSL 时改为调 `hpc.sh`（五仓续迁搁置）

### 日常验收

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

---

## 归档（契约正文 + 已拍板）

<details>
<summary>点击展开</summary>

### 定位

AI_HPC 只负责连接三个北大 HPC 集群（`wm1`、`wmsk1`、`wm2`）。求解器仓通过本契约调用连接层，**不在 AI_HPC 内引用外仓路径**。

### I1：环境变量

```bash
# WSL（现行）
export AI_HPC_ROOT=/path/to/AI_HPC
"$AI_HPC_ROOT/scripts/hpc.sh" --cluster wm2 --action ensure-session
```

```powershell
# Windows（过渡 / 密码）
$env:AI_HPC_WIN_ROOT = "D:\path\to\AI_HPC"
& "$env:AI_HPC_WIN_ROOT\scripts\hpc_wsl.ps1" -Cluster wm2 -Action ensure-session
```

### I2：各仓 `config/hpc.toml`

```toml
ai_hpc_root = "/path/to/AI_HPC"   # WSL
# ai_hpc_win_root = "D:/path/to/AI_HPC"  # Windows 过渡（修路/密码）
default_cluster = "wm2"
```

### 支持的 Action（名称两端对齐）

| Action | 用途 |
|--------|------|
| `ensure-session` / `connect` | 探活 + 修路 + 建会话（WSL：TOTP 自动） |
| `session-status` | data/login：healthy / stale / missing |
| `probe-network` / `repair-routes` / `repair-routes-elevated` | 网络 |
| `doctor` | 综合诊断 |
| `upload` / `download` / `run` | 薄传输原语（低层；推荐清单驱动 `transfer-apply`） |
| `transfer-apply` | 按 `hpc_transfer.toml` 批量上传/下载（**仅** `hpc.sh` / WSL） |
| `quota` / `quota-json` | 存储配额（**仅** `hpc.sh` / WSL） |
| `close-session` | 关闭 ControlMaster |
| `set-password` 等 | **仅** `hpc_wsl.ps1`（DPAPI） |

### 传输清单（hpc_transfer.v1）

- 权威 schema：`schemas/hpc_transfer.v1.json`
- 外仓算例根：`hpc_transfer.toml`；不含 cluster / Slurm / module
- 运行时：`transfer-apply` 校验清单 → 规划路径 → 复用 `upload`/`download` 传输；`download_optional` 与 glob 模式在 v1 apply 中未实现（glob 会报错）

### 节点约定

| 节点 | 用途 |
|------|------|
| `*-data` | upload、download |
| `*-login` | 远端命令 |

### 已拍板

| # | 结论 |
|---|------|
| Q8 | 外仓接入 **I1+I2** |
| 2026-08-07 | WSL 原生为推荐路径；弹窗系 OTP 废弃 |

### Windows 期验收摘要

- 2026-07-13 connection_smoke wm2；2026-07-14 三仓三集群门禁（见 `pipeline/docs/engineering_closure_plan.md`）

</details>

---

*最后更新：2026-08-12 — 增加 `transfer-apply`（WSL-only）*
