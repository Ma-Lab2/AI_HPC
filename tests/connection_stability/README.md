# 连接稳定性测试

半自动门禁：脚本经 WSL `hpc.sh` 做探测、计时、写 JSON 报告；VPN 切换与 OTP 输入需人工配合。

## 门槛

| 场景 | 条件 |
|------|------|
| S1 | 校园 WLAN、VPN 关 → ensure-session 成功 |
| S2 | 校园 WLAN + Anycast VPN → ensure-session 成功 |
| S5 | 已有 healthy 会话时 toggle VPN → 30s 内恢复 |
| S6 | 三集群并行 + S5 同等条件 |

OTP（S1/S2 若需手输）：O2 ≤5s，反馈 O2a ≤0.5s（见 WSL `~/.local/share/AI_HPC/otp_timing.json`）。

## 运行

WSL（推荐，直调 `hpc.sh`）：

```bash
./tests/connection_stability/run_matrix.sh --phase core --cluster wm2
```

Windows PowerShell（经 `wsl.exe` 调同一 `hpc.sh`）：

```powershell
cd D:\code\AI_HPC
.\tests\connection_stability\run_matrix.ps1 -Phase core -Cluster wm2
.\tests\connection_stability\run_matrix.ps1 -Phase full
```

Harness 经 WSL `./scripts/hpc.sh` 调用（bash 直调或 PowerShell 经 `wsl.exe`）；不再经 `hpc_wsl.ps1` 走日常 action。

报告写入 `tests/connection_stability/results/`（已 gitignore）。

门禁与 git push 策略见 [`docs/plan_connection_stability.md`](../../docs/plan_connection_stability.md)。
