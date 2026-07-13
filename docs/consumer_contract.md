# 外仓接入契约

AI_HPC 只负责连接三个北大 HPC 集群（`wm1`、`wmsk1`、`wm2`）。求解器仓（SMILEI、FLASH 等）通过本契约调用连接层，**不在 AI_HPC 内引用外仓路径**。

## 定位 AI_HPC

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

## 支持的 Action

| Action | 用途 |
|--------|------|
| `connect` | banner 探测 + 修路 + OTP 建会话 |
| `ensure-session` | 会话不可用则弹 OTP |
| `session-status` | data/login：healthy / stale / missing |
| `probe-network` | TCP + banner + 路由诊断 |
| `repair-routes` / `repair-routes-elevated` | 修 `/32` 主机路由 |
| `doctor` | WSL / DNS / 网络综合诊断 |
| `upload` / `download` / `run` | 薄传输原语 |
| `quota` | 查询 HOME 存储配额 |
| `close-session` | 关闭 ControlMaster |
| `set-password` / `password-status` / `clear-password` | DPAPI 门户密码 |

除密码管理 action 外，均需 `-Cluster wm1|wmsk1|wm2`。

## 传输清单（hpc_transfer.v1）

- **权威 schema**：`schemas/hpc_transfer.v1.json`（本仓拥有）
- 外仓在算例根放置 `hpc_transfer.toml`，可 vendoring schema
- 清单只描述 upload/download 文件集，**不含** cluster / Slurm / module

校验：

```powershell
.\scripts\validate-manifest.ps1 -ManifestPath D:\path\to\case\hpc_transfer.toml
```

## 节点约定

| 节点 | 用途 |
|------|------|
| `*-data` | upload、download |
| `*-login` | 远端命令（`sbatch`、`squeue` 等由外仓封装） |

## 验收

外仓集成后建议跑：

```powershell
.\demos\connection_smoke\validate.ps1 -Cluster wm2
```

连接稳定性门禁见 `tests/connection_stability/` 与 `docs/plan_connection_stability.md`。
