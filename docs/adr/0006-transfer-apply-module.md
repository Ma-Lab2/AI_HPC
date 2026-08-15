# Transfer apply owns plan and apply; transport is injected

传输清单的 plan 已是可测 module，apply（叶子名、`as_file`、mkdir、循环载荷）已收进同一传输清单应用 module：公开仍是 `transfer-apply`；单文件 `upload` / `download` 也经同一 `apply_upload_op` / `apply_download_op`，不在 bash 留第二份规则。载荷经注入的 transport（生产走日常连接编排的 `ssh` / `put` / `get`，测试走假 transport）。`hpc.sh` 只做 CLI adapter。以免 apply 失败时人要同时读 bash 和 plan，也避免传输清单应用直接起 ssh 旁路日常连接编排（ADR-0005）。