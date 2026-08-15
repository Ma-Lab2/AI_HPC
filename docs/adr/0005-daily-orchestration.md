# Daily connection orchestration owns wait, unprivileged repair, and payload retry

`ensure_network` 的 wait 循环、elevation 的英文 stderr grep、以及 `transport_ssh` / `transport_scp` 两套 WAIT 策略曾留在 `hpc.sh`，是为了不让 SSH 控制核（ADR-0002）或网络路径（ADR-0003）变成编排器，不是因为编排属于 bash。我们抽出独立的日常连接编排模块：独占首次 path-up 的 `--wait`、无提权修路、以及 ssh/put/get 同一套「失败则再修一次、不再 wait」的 retry；`hpc.sh` 只做 CLI adapter。会话模块仍独占就绪，控制核仍独占 OpenSSH 控制面（选项向量交给本模块的 payload adapter，核不跑载荷），网络路径仍独占 banner 与失败三态。本模块不自动 UAC，不把 doctor / `probe-network` / 人发起的 `repair-routes-elevated` 收进来。
