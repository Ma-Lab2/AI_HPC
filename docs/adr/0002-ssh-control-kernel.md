# SSH control kernel owns the OpenSSH control plane; session still owns readiness

选项、ControlPath 和 probe 曾在 bash transport、会话库 backend、interactive 助手里各写一份，probe 口径和 socket 端口已经分叉。我们抽出独立的 SSH 控制核：独占选项向量与 ControlPath 身份（含配置端口），并执行 `-O check` / probe / `-O exit`；返回 control/probe 事实，**不**分类 `healthy`/`stale`/`missing`。会话模块仍是就绪权威（ADR-0001）；`hpc.sh` 启动时向核取一次选项后自己跑载荷 `ssh`/`scp`，失败重试与 `ensure_network` 仍留 bash，以免核变成跨网络+会话的编排器，也避免把原架构报告的「probe → ReadyState」做成第二套就绪定义。
