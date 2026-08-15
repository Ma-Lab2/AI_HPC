# Cluster config loads once; hpc.sh is not a config client

`hpc.sh` 曾把集群配置当 CLI：resolve / validate / 按 key `get` 各起一次进程，嵌套 `hpc_endpoints` 再内联 Python；日常连接编排构造时网络路径与会话又各自 `load_config`。我们深化 `load_config` 为唯一加载 interface（返回 mapping）：WSL 入口 resolve 路径一次再 dump 标量；同一 Python 进程内 `from_mapping` 吃这一份 mapping，不再各自读盘。`get` 可留作人用调试，日常入口不用。Windows 修路仍本机读同一份已被 WSL 校验过的 JSON，不把提权进程绑到 WSL Python（ADR-0003）。以免嵌套键泄漏进 bash，也避免把配置模块做成第三条 shallow CLI。
