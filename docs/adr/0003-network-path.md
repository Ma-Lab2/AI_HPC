# Network path owns SSH-banner reachability; session and kernel stay out

Banner 探活与失败原因曾在 `hpc.sh` 与 `hpc_route_lib.ps1` 各写一份，谓词已经分叉（`SSH-` vs `SSH-2.0-`），bash 还另猜 Ivanti。我们抽出独立的网络路径模块：WSL 侧执行 banner（ident 以 `SSH-` 开头；Data 与 Login 两端都通），对外只给 `no_campus_path` / `vpn_expired` / `needs_elevation`；Windows 修路内环用同契约本机探测，公开 `probe-network` 委托 WSL，`repair-*` 仍本机。会话模块仍是就绪权威（ADR-0001），SSH 控制核仍是 OpenSSH 控制面（ADR-0002）。wait 与无提权修路编排属日常连接编排（ADR-0005），不进本模块；UAC 仍是人跑 `repair-routes-elevated`，编排器不自动提权。以免把校园网故障并进 `healthy`/`stale`/`missing`，也避免提权进程经 WSL 探 banner，或把原架构报告的「探测漏进就绪」做成第二套会话定义。
