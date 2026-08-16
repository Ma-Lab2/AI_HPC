# First-run collection: TTY for secrets, no Cursor popups

打开本仓的 agent 可以引导首次清单，但收集面按输入种类分开。门户密码和 TOTP 金钥只在成员自己的交互式 WSL 终端交给 `store-credentials`，不进对话、不进 Cursor 弹窗、没有查看明文的公开命令。学号可以告诉 agent 并写入本地配置（它本来就会出现在登录名里）。wm2 回退 IP 由本机解析写入，不要求人填占位地址。默认在校园网：Ivanti 和 UAC 只在路径失败为无校园路径 / VPN 过期 / 需提权修路时才提示。外仓指针没有工作面则跳过，有则 agent 写；用户级说明书链接由 agent 代建。拒绝用本仓自绘窗或对话代收秘密（OTP 弹窗已删），以免秘密进 transcript，也避免第二套写入入口。
