# 连接稳定性硬化计划

> **交接文档**：只维护「现状」与「后续」；已完成决策见文末归档。

---

## 现状

| 项 | 状态 |
|----|------|
| Windows core 门禁 S1/S2/S5 | **已通过**（wm2，2026-07-13） |
| connection_smoke（wm2） | **已通过** |
| WSL 原生路径 + Anycast 开/关 | **已通过**（2026-08-07，`hpc.sh`；不断连） |
| TOTP 零输入建会话 / watchdog 重建 | **已通过**（2026-08-07） |
| S6 三集群 + `v0.1-stable` tag | **未跑**（可选后期门禁） |

权威入口现为 WSL：`scripts/hpc.sh`。Windows `hpc_wsl.ps1` 留守密码管理与过渡。  
WSL 迁移归档：`pipeline/docs/plan_ai_hpc_wsl_migration_20260807.md`。

### 日常 smoke（WSL）

```bash
./scripts/hpc.sh --cluster wm2 --action doctor
./scripts/hpc.sh --cluster wm2 --action ensure-session
./scripts/hpc.sh --cluster wm2 --action run --remote-command hostname
```

---

## 后续（可选）

1. **后期 full 门禁（S6）**：三集群矩阵通过后 `git tag v0.1-stable && git push --tags`
2. **多集群 smoke**：wm1 / wmsk1（需要时再跑）
3. **Windows 矩阵 S5 人工复验**：仅当仍依赖 `hpc_wsl.ps1` OTP 弹窗路径时（WSL Anycast 已验）

| 指标 | 门槛 | 备注 |
|------|------|------|
| VPN 热切换 | 已有连接不断；新探 banner 通 | WSL 2026-08-07 ✅ |
| OTP（TOTP 自动） | 零输入；窗口剩余不足 3s 则等下一窗 | ✅ |
| tag 门禁 | S6 pass | 未做 |

---

## 归档（已拍板决策 + Windows 期交付）

<details>
<summary>点击展开</summary>

| # | 议题 | 结论 |
|---|------|------|
| Q1 | VPN 热切换 | **B**：30s 恢复，零 OTP（Windows 矩阵）；WSL 侧改为 /32 持久 + 不断连实测 |
| Q2 | 测试矩阵 | 前期 S1+S2+S5；后期 S6 |
| Q3 | OTP 响应 | **O2** ≤5s；其后 **TOTP 全自动**（D5，2026-08-07） |
| Q4 | 仓边界 | **R2** |
| Q5 | 测试形态 | **T1** 半自动 |
| Q6 | Git 门禁 | **G2** |
| Q7 | 远程仓 | 私人仓 **AI_HPC** |
| Q8 | 外仓接入 | **I1+I2** |

### Windows core 门禁报告（wm2 · 2026-07-13）

| 场景 | 结果 | 备注 |
|------|------|------|
| S1 | pass | `tests/connection_stability/results/S1_20260713_191905.json` |
| S2 | pass | 曾弹 OTP 一次 |
| S5 | pass | `recovery_seconds=3`；矩阵跑时未人工切 Anycast |

### 已交付（Windows 期）

- `demos/connection_smoke/`、`tests/connection_stability/`、`docs/consumer_contract.md`
- O2：`hpc_ssh_interactive.py` 渐进提示 + 内联 probe

### WSL 期（2026-08-07，已归档）

- `hpc.sh` / TOTP / quota.py / watchdog；pipeline 切 WSL；PersistentStore `/32`；Anycast 开/关实测  
- 全文：`pipeline/docs/archive/plan_ai_hpc_wsl_migration_20260807_archive.md`

</details>

---

*最后更新：2026-08-07 — WSL 路径与 Anycast 门禁归档；S6 tag 仍为可选项*
