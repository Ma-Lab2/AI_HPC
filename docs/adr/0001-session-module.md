# Session module owns readiness; transport stays outside

SSH 会话曾在 WSL bash、Windows PowerShell 和 OTP 弹窗里各写一套「就绪 / 重建」，同名 action 行为不同。我们把判定与重建收进唯一的会话模块（Python），`hpc.sh` 只做 CLI 与网络编排；载荷 `ssh`/`scp` 仍走 transport，且必须先 ensure 本次角色。公开建连动词只留 `ensure-session`（废弃 `connect`），因为调用方是 AI 自动确保就绪，不是人点一次「连上」。会话模块不修 VPN/路由，避免把校园网故障变成反复 TOTP。传输控制核（共享 ControlPath）留待后续切片，以免本轮把会话边界和 SSH 内核缠死。
