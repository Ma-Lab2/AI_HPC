# 外仓接入契约

> **交接文档**：只维护「现状」与「后续」；契约正文与已验收项见文末归档。

---

## 现状

| 项 | 状态 |
|----|------|
| 契约文档（I1+I2） | **已交付** |
| `hpc_transfer.v1` schema + 校验器 | **已交付** |
| `connection_smoke`（wm2） | **已通过** — 2026-07-13 19:25 |
| manifest 校验（example） | **已通过** |
| `ensure-session` / `session-status` | **已通过**（data + login healthy） |
| 外仓实际集成（SMILEI/FLASH/pipeline） | **已落地** — 2026-07-14 三集群门禁 |

### 外仓集成验收（2026-07-14）

三仓 `config/hpc.local.toml` + `common.py` 已接入 `hpc_wsl`；`workspace_paths.toml` 已删除。  
三集群 × 三门禁（SMILEI B + FLASH smoke + joint_test）全绿 — 详见 `pipeline/docs/engineering_closure_plan.md`。

### 连接层验收（wm2 · 2026-07-13）

| 检查项 | 结果 | 备注 |
|--------|------|------|
| `connect` | pass | banner 双端 ok，OTP 会话就绪 |
| `session-status` | pass | data/login 均 `healthy` |
| `upload` → `run` → `download` | pass | token `ai_hpc_smoke_wm2_20260713192555` |
| `ensure-session` | pass | 已有会话，无 OTP 弹窗 |
| `validate-manifest.ps1` | pass | `schemas/hpc_transfer.v1.example.toml` |

---

## 后续

1. **连接稳定性**：日常 smoke + 见 [`plan_connection_stability.md`](plan_connection_stability.md)（S6 / tag 门禁）
2. **多集群 smoke**（可选）：`.\demos\connection_smoke\validate.ps1 -Cluster wm1|wmsk1`
3. **外仓算例清单**：在算例根放置 `hpc_transfer.toml`，用 `validate-manifest.ps1` 校验后接入 upload/download

### 日常验收命令

```powershell
cd D:\code\AI_HPC
.\demos\connection_smoke\validate.ps1 -Cluster wm2
.\scripts\validate-manifest.ps1 -ManifestPath <case_root>\hpc_transfer.toml
```

---

## 归档（契约正文 + 已拍板决策）

<details>
<summary>点击展开</summary>

### 定位

AI_HPC 只负责连接三个北大 HPC 集群（`wm1`、`wmsk1`、`wm2`）。求解器仓（SMILEI、FLASH 等）通过本契约调用连接层，**不在 AI_HPC 内引用外仓路径**。

### I1：环境变量（Agent / 本机脚本）

```powershell
$env:AI_HPC_ROOT = "D:\code\AI_HPC"
& "$env:AI_HPC_ROOT\scripts\hpc_wsl.ps1" -Cluster wm2 -Action ensure-session
```

### I2：各仓 `config/hpc.toml`（可进 git）

```toml
ai_hpc_root = "D:/code/AI_HPC"
default_cluster = "wm2"
```

Python 示例：

```python
import os
import subprocess

def hpc_wsl(action: str, cluster: str = "wm2", **kwargs) -> None:
    root = os.environ.get("AI_HPC_ROOT")
    if not root:
        raise RuntimeError("Set AI_HPC_ROOT or read config/hpc.toml")
    cmd = [
        "powershell", "-NoProfile", "-File",
        os.path.join(root, "scripts", "hpc_wsl.ps1"),
        "-Action", action, "-Cluster", cluster,
    ]
    for key, value in kwargs.items():
        cmd.extend([f"-{key}", str(value)])
    subprocess.run(cmd, check=True)
```

### 支持的 Action

| Action | 用途 |
|--------|------|
| `connect` | banner 探测 + 修路 + OTP 建会话 |
| `ensure-session` | 会话不可用则弹 OTP |
| `session-status` | data/login：healthy / stale / missing |
| `probe-network` | TCP + banner + 路由诊断 |
| `repair-routes` / `repair-routes-elevated` | 修 `/32` 主机路由 |
| `doctor` | WSL / DNS / 网络综合诊断 |
| `upload` / `download` / `run` | 薄传输原语 |
| `quota` | 查询 HOME 存储配额（login 节点，人类可读输出） |
| `quota-json` | 同上，stdout 输出结构化 JSON（外仓 preflight / storage_gate 用） |
| `close-session` | 关闭 ControlMaster |
| `set-password` / `password-status` / `clear-password` | DPAPI 门户密码 |

除密码管理 action 外，均需 `-Cluster wm1|wmsk1|wm2`。

### 传输清单（hpc_transfer.v1）

- **权威 schema**：`schemas/hpc_transfer.v1.json`（本仓拥有）
- 外仓在算例根放置 `hpc_transfer.toml`，可 vendoring schema
- 清单只描述 upload/download 文件集，**不含** cluster / Slurm / module

### 节点约定

| 节点 | 用途 |
|------|------|
| `*-data` | upload、download |
| `*-login` | 远端命令（`sbatch`、`squeue` 等由外仓封装） |

### 已拍板决策

| # | 议题 | 结论 |
|---|------|------|
| Q8 | 外仓接入 | **I1+I2** |

</details>

---

*最后更新：2026-07-14 — 外仓集成已落地（三集群门禁）；连接层 smoke 见 2026-07-13 记录*
