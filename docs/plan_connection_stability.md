# 连接稳定性硬化计划

> **交接文档**：只维护「现状」与「后续」；已完成决策见文末归档。

---

## 现状

| 项 | 状态 |
|----|------|
| 计划文档 | 已创建 |
| 阶段 A（R2 清理） | 进行中 |
| 阶段 B（测试套件 + O2 埋点） | 待开始 |
| 阶段 C（git + GitHub） | 待 S1/S2/S5 门禁通过 |
| S1/S2/S5 实测 | 未跑（需本机校园网 + OTP） |
| S6 实测 | 未跑（后期） |

**当前阻塞**：无（实施中）

---

## 后续

1. 完成阶段 A：删跨仓引用、`connection_smoke`、`.gitignore`、`consumer_contract.md`
2. 完成阶段 B：`tests/connection_stability/` + OTP O2 时间戳
3. 本机跑门禁：`.\tests\connection_stability\run_matrix.ps1 -Phase core`
4. S1+S2+S5 全绿 → `git init`、首次 commit、推 `AI_HPC` 私人仓
5. S6 全绿 → `git tag v0.1-stable`

### 验收门槛（摘要）

| 指标 | 门槛 |
|------|------|
| VPN 热切换（S5） | 30s 内恢复，`otp_popup_count = 0` |
| OTP 提交后（O2） | ≤5s；UI/CLI 反馈 ≤0.5s |
| 首次 push 门禁 | S1 + S2 + S5 pass |
| tag 门禁 | S6 pass |

### 跑测试

```powershell
cd D:\code\AI_HPC
.\tests\connection_stability\run_matrix.ps1 -Phase core    # S1→S2→S5
.\tests\connection_stability\run_matrix.ps1 -Phase full   # 含 S6
.\demos\connection_smoke\validate.ps1 -Cluster wm2       # 快速 smoke
```

---

## 归档（已拍板决策）

<details>
<summary>点击展开 — grilling 结论（2026-07-13）</summary>

| # | 议题 | 结论 |
|---|------|------|
| Q1 | VPN 热切换 | **B**：可短暂断，30s 恢复，零 OTP |
| Q2 | 测试矩阵 | 前期 S1+S2+S5；后期 S6；不测 S3/S4 |
| Q3 | OTP 响应 | **O2**：提交后 ≤5s，反馈 ≤0.5s |
| Q4 | 仓边界 | **R2** |
| Q5 | 测试形态 | **T1** 半自动 |
| Q6 | Git 门禁 | **G2** |
| Q7 | 远程仓 | 私人仓 **AI_HPC** |
| Q8 | 外仓接入 | **I1+I2**（`AI_HPC_ROOT` + 各仓 `hpc_config.toml`） |

### R2 清理范围

- 删 `examples/workspace_paths.example.toml`、README 跨仓链接
- 新增 `demos/connection_smoke/`（无 Slurm）
- 保留 `schemas/hpc_transfer.v1.*`
- 新增 `docs/consumer_contract.md`
- `tmp/`、`tests/connection_stability/results/` → `.gitignore`

### 测试场景

| 代号 | 场景 |
|------|------|
| S1 | 校园 WLAN，VPN 关 |
| S2 | 校园 WLAN + Anycast VPN |
| S5 | 已有 healthy 会话时 toggle VPN |
| S6 | wm1+wmsk1+wm2 并行会话后再 S5 |

</details>

---

*最后更新：2026-07-13 — 计划创建，实施启动*
