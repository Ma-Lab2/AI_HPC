# 首次配置

成员先在 WSL 克隆本仓，再完成以下步骤。凭据由成员在自己的交互式终端输入，agent 负责其余配置。

## 1. 集群配置

成员提供学号，agent 按[集群配置](config.md#首次设置)复制模板、填写学号并解析 wm2 回退地址。至少配置一个实际使用的集群，配置文件留在本机。

完成时，本机配置已通过校验，学号和地址均为实际值。

## 2. 保存凭据

成员在自己的交互式 WSL 终端运行以下命令，省略 `--cluster`。

```bash
./scripts/hpc.sh --action store-credentials
```

依次输入门户密码、TOTP 种子。种子来自手机 authenticator 中该账户的金钥，形式为 base32 或 `otpauth://`。密码和种子仅在终端交给凭据模块。

完成时，命令确认凭据已保存。

## 3. 技能链接与建连

Agent 建立用户级链接，让工作仓库能发现本仓技能。客户端有独立发现目录时，链接到其用户级 `skills/`。

```bash
ln -s <单仓根>/.agents/skills/hpc ~/.agents/skills/hpc
```

默认使用校园网，配置和凭据就绪后验证实际使用的集群。

```bash
./scripts/hpc.sh --cluster wm2 --action ensure-session
```

完成时，data 与 login 两侧均为 `healthy`，建连无凭据输入提示。

### 路径失败时

- `no_campus_path` 或 `vpn_expired` 时，在 Windows 打开或重新连接 Ivanti。
- `needs_elevation` 时运行以下命令，并在 Windows 系统 UAC 上确认。

```bash
./scripts/hpc.sh --cluster wm2 --action repair-routes-elevated
```

修复后重试建连。其他失败沿[连接诊断](connection.md#常用诊断)处理。

## 4. 工作仓库指针

已有工作仓库时，agent 在其中写入本机 `config/hpc.toml`。尚无工作仓库时，首次打开工作仓库再做。

```toml
ai_hpc_root = "/path/to/AI_HPC"
default_cluster = "wm2"
```

`ai_hpc_root` 使用 WSL 单仓根，配置不入库。完成时，工作仓库可按[接入契约](consumer_contract.md)调用该路径的 `scripts/hpc.sh`。
