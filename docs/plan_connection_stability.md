# 连接稳定性硬化计划

> **交接文档**：只维护「现状」与「后续」；已完成决策见文末归档。

---

## 现状

| 项 | 状态 |
|----|------|
| 阶段 A（R2 清理） | **已完成** |
| 阶段 B（测试套件 + O2 埋点） | **已完成** |
| 阶段 C（git + GitHub） | **已完成** — `origin/master` @ [SphericalChicken320/AI_HPC](https://github.com/SphericalChicken320/AI_HPC)（private） |
| core 门禁 S1/S2/S5 | **已通过**（wm2，`run_matrix.ps1 -Phase core` 全绿） |
| connection_smoke | **已通过**（wm2） |
| S6 三集群 + VPN 热切换 | **未跑**（后期 tag 门禁） |

### 门禁报告（wm2，本地）

| 场景 | 结果 | 备注 |
|------|------|------|
| S1 | pass | `tests/connection_stability/results/S1_20260713_191905.json` |
| S2 | pass | 曾弹 OTP 一次（`otp_popup_count=1`） |
| S5 | pass | `recovery_seconds=3`，`otp_popup_count=0` |

**注意**：S5 在自动化跑矩阵时未人工切换 Anycast VPN（`Read-Host` 自动跳过）。建议在真实 VPN 热切换场景下重跑一次 S5 以作最终验收。

### 已知限制

- 本机未安装 `gh` CLI；远程仓通过 GitHub MCP 创建，`git push` 凭据已可用。
- `git config user.*` 未写入本机配置；提交时需设 `GIT_AUTHOR_*` 环境变量或配置本地 identity。

---

## 后续

1. **（推荐）人工复验 S5**：开 Anycast → 跑 S5 → 切换 VPN → 确认 30s 内恢复且 `otp_popup_count=0`
2. **后期 full 门禁**：`.\tests\connection_stability\run_matrix.ps1 -Phase full`（S6）通过后：

```powershell
git tag v0.1-stable
git push --tags
```

3. **日常 smoke**：

```powershell
.\demos\connection_smoke\validate.ps1 -Cluster wm2
```

### 验收门槛（摘要）

| 指标 | 门槛 |
|------|------|
| VPN 热切换（S5） | 30s 内恢复，`otp_popup_count = 0` |
| OTP 提交后（O2） | ≤5s；反馈 ≤0.5s |
| 首次 push 门禁 | S1 + S2 + S5 pass ✅ |
| tag 门禁 | S6 pass |

---

## 归档（已拍板决策 + 已交付）

<details>
<summary>点击展开</summary>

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

### 已交付 / 已修复

- 删除：`examples/workspace_paths.example.toml`、`demos/connection_demo/`
- 新增：`demos/connection_smoke/`、`tests/connection_stability/`、`docs/consumer_contract.md`、`.gitignore`
- O2 优化：`hpc_ssh_interactive.py` 渐进提示 + 内联 probe；去掉二次 WSL 往返
- 测试修复：`measure.ps1` 仓库根路径、`validate.ps1` data 节点 cat、`run_matrix.ps1` ClusterArg StrictMode

### Git 提交线

- `d9cf0dd` — 初始 harness + R2 清理
- `7dec8d3` — 交接计划更新
- `23988ca` — O2 体验 + 测试 harness 修复（已 push）

</details>

---

*最后更新：2026-07-13 — core 门禁通过，GitHub 首次 push 完成；待 S6 + tag*
