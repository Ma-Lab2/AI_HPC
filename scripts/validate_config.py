#!/usr/bin/env python3
"""CLI wrapper for hpc_config_lib.validate (hpc_ai_config.v1)."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import hpc_config_lib  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        print(
            "Usage: validate_config.py <configs/hpc_ai_config.CLUSTER.json>",
            file=sys.stderr,
        )
        return 2
    return hpc_config_lib.main(["validate", sys.argv[1]])


if __name__ == "__main__":
    raise SystemExit(main())
