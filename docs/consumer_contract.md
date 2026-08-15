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

**推荐调用（WSL）：** 外仓指针解析到 WSL 仓根后：

```bash
"$ai_hpc_root/scripts/hpc.sh" --cluster wm2 --action ensure-session
```

**首次清单（成员在仓内完成）：** 集群配置 → `./scripts/hpc.sh --action store-credentials`（无 `--cluster`，两次 CLI 提示）→ Windows Ivanti → `./scripts/hpc.sh --cluster <集群> --action repair-routes-elevated`（UAC）→ 外仓 `config/hpc.toml` 只写 `ai_hpc_root` → `ln -s` 技能到 `~/.agents/skills/hpc`。详见仓根 `README.md`。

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

### I1：外仓指针（现行）

外仓 `config/hpc.toml` 解析出 WSL 仓根后：

```bash
"$ai_hpc_root/scripts/hpc.sh" --cluster wm2 --action ensure-session
```

日常与验收均经 WSL `hpc.sh`；Windows 残留入口 `hpc_wsl.ps1` 不作为调用方式。

### I2：各仓 `config/hpc.toml`

```toml
ai_hpc_root = "/path/to/AI_HPC"   # WSL
default_cluster = "wm2"
```

### 支持的 Action（名称两端对齐）

| Action | 用途 |
|--------|------|
| `ensure-session` | 探活 + 修路 + 建会话（WSL：TOTP 自动） |
| `session-status` | data/login：healthy / stale / missing |
| `probe-network` / `repair-routes` / `repair-routes-elevated` | 网络（`repair-*` 经 `hpc.sh` 调 Windows 内部实现） |
| `doctor` | 综合诊断 |
| `upload` / `download` / `run` | 薄传输原语（低层；推荐清单驱动 `transfer-apply`） |
| `transfer-apply` | 按 `hpc_transfer.toml` 批量上传/下载（**仅** `hpc.sh` / WSL） |
| `quota` / `quota-json` | 存储配额（**仅** `hpc.sh` / WSL） |
| `close-session` | 关闭 ControlMaster |
| `store-credentials` | 首次清单：一步存门户密码 + TOTP（无 `--cluster`） |

`hpc_wsl.ps1` 仅内部 DPAPI 写入与提权修路；不在上表公开 interface 内。

### 传输清单（hpc_transfer.v1）

- 权威 schema：`schemas/hpc_transfer.v1.json`
- 外仓算例根：`hpc_transfer.toml`；不含 cluster / Slurm / module
- 运行时：`transfer-apply` 校验清单 → 规划路径 → 经传输清单应用 module 载荷（日常连接编排 `ssh` / `put` / `get`）；`download_optional` 与 glob 模式在 v1 apply 中未实现（glob 会报错）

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

*最后更新：2026-08-13 — 残留入口收窄；日常与验收只走 WSL `hpc.sh`*
