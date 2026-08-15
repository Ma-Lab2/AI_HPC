# Credentials module owns retrieve; only the fill-in helper sees portal password

门户密码与 TOTP 曾散在会话库内嵌 PowerShell 解密、环境变量 `HPC_SSH_PASSWORD`、建连助手自读种子、doctor 再 `Test-Path` 四处，调用方必须知道 DPAPI 路径和 env 编排。我们抽出独立的凭据模块：WSL 侧取出（密码经 Windows DPAPI adapter；TOTP 码在验证码提示出现时生成，含窗口边界等待），doctor 只问配置是否有效，种子明文不对外。TOTP crypto 与生码等待不是第二套公开 CLI。会话模块仍是就绪权威（ADR-0001），只检查「密码是否已配置」再拉起建连助手；助手自动填答服务器的 keyboard-interactive，人在有凭据时零输入。Windows 残留入口仍只做 set/status/clear，不提供 get-password；写入与取出与凭据模块走同一 DPAPI adapter，残留不再自备第二套加密或内联解密。不把凭据并进会话、控制核（ADR-0002）或网络路径（ADR-0003），也不把密码迁到 WSL，以免会话再次成为密钥搬运工，或把「SSH 还在问密码」误读成「人还要打字」。
