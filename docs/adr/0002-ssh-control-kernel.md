# SSH control kernel owns the OpenSSH control plane; session still owns readiness

选项、ControlPath 和 probe 曾在 bash transport、会话库 backend、interactive 助手里各写一份，probe 口径和 socket 端口已经分叉。我们抽出独立的 SSH 控制核：独占选项向量与 ControlPath 身份（含配置端口），并执行 `-O check` / probe / `-O exit`；返回 control/probe 事实，**不**分类 `healthy`/`stale`/`missing`。会话模块仍是就绪权威（ADR-0001）。载荷执行与失败重试属日常连接编排（ADR-0005）：生产 payload adapter 向核取一次选项向量，核不跑 `ssh`/`scp`，以免核变成跨网络+会话的编排器，也避免把原架构报告的「probe → ReadyState」做成第二套就绪定义。
