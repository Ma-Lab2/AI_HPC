# 连接稳定性硬化计划

> **交接文档**：只维护「现状」与「后续」；已完成决策见文末归档。

---

## 现状

| 项 | 状态 |
|----|------|
| 阶段 A（R2 清理） | **已完成** |
| 阶段 B（测试套件 + O2 埋点） | **已完成** |
| 阶段 C（git） | **已 init + 首次 commit**（`d9cf0dd`） |
| 阶段 C（GitHub push） | **阻塞** — 等待 S1/S2/S5 门禁 |
| S1/S2/S5 实测 | **未跑** — 当前网络 banner 探测失败 |
| S6 实测 | 未跑（后期） |

### 当前阻塞

`doctor` 显示 wm2 两端 **tcp=ok banner=fail**（WLAN + Anycast VPN 均在）。需先恢复 HPC 网络路径后再跑门禁：

```powershell
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action repair-routes-elevated
.\scripts\hpc_wsl.ps1 -Cluster wm2 -Action probe-network
```

确认 banner 通过后，再跑：

```powershell
.\tests\connection_stability\run_matrix.ps1 -Phase core -Cluster wm2
```

---

## 后续

1. **恢复网络**：`repair-routes-elevated` → `probe-network` banner 双 ok
2. **跑 core 门禁**：S1 → S2 → S5 全 `pass: true`（报告在 `tests/connection_stability/results/`）
3. **推 GitHub**（G2 首次 push 条件满足后）：

```powershell
cd D:\code\AI_HPC
gh repo create AI_HPC --private --source=. --remote=origin --push
# 若远程已存在：git remote add origin https://github.com/SphericalChicken320/AI_HPC.git && git push -u origin master
```

4. **后期**：`run_matrix.ps1 -Phase full`（S6）通过后 `git tag v0.1-stable && git push --tags`

### 验收门槛（摘要）

| 指标 | 门槛 |
|------|------|
| VPN 热切换（S5） | 30s 内恢复，`otp_popup_count = 0` |
| OTP 提交后（O2） | ≤5s；反馈 ≤0.5s |
| 首次 push 门禁 | S1 + S2 + S5 pass |
| tag 门禁 | S6 pass |

### 快速 smoke（单集群）

```powershell
.\demos\connection_smoke\validate.ps1 -Cluster wm2
```

---

## 归档（已拍板决策）

<details>
<summary>点击展开 — grilling 结论 + 已完成实施（2026-07-13）</summary>

| # | 议题 | 结论 |
|---|------|------|
| Q1 | VPN 热切换 | **B**：30s 恢复，零 OTP |
| Q2 | 测试矩阵 | 前期 S1+S2+S5；后期 S6 |
| Q3 | OTP 响应 | **O2** ≤5s，反馈 ≤0.5s |
| Q4 | 仓边界 | **R2** |
| Q5 | 测试形态 | **T1** 半自动 |
| Q6 | Git 门禁 | **G2** |
| Q7 | 远程仓 | 私人仓 **AI_HPC**（`SphericalChicken320/AI_HPC`） |
| Q8 | 外仓接入 | **I1+I2** |

### 已交付文件

- 删除：`examples/workspace_paths.example.toml`、`demos/connection_demo/`
- 新增：`demos/connection_smoke/`、`tests/connection_stability/`、`docs/consumer_contract.md`、`.gitignore`
- 修改：`hpc_ssh_interactive.py`（O2 时间戳）、`hpc_session_lib.ps1`、`hpc_wsl.ps1`（弹窗计数）、`README.md`

</details>

---

*最后更新：2026-07-13 — 代码已 commit，等待本机网络门禁 + GitHub push*
