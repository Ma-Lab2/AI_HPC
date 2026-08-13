#!/usr/bin/env python3
"""Unit tests for scripts/hpc_session_lib.py (injected fake SSH backend)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Literal

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_session_lib  # noqa: E402

Role = Literal["Data", "Login"]


class FakeSshBackend:
    def __init__(self) -> None:
        self.control: dict[str, bool] = {}
        self.probe: dict[str, bool] = {}
        self.opened: list[Role] = []
        self.exited: list[str] = []
        self.stale_removed: list[str] = []
        self.open_should_fail: set[Role] = set()

    def control_check(self, spec: str) -> bool:
        return self.control.get(spec, False)

    def remote_probe(self, spec: str, token: str) -> bool:
        del token
        return self.probe.get(spec, False)

    def exit_master(self, spec: str) -> None:
        self.exited.append(spec)
        self.control[spec] = False
        self.probe[spec] = False

    def remove_stale_socket(self, hostname: str, spec: str) -> None:
        del hostname
        self.stale_removed.append(spec)

    def open_session(
        self, role: Role, spec: str, hostname: str, token: str, label: str
    ) -> None:
        del hostname, token, label
        if role in self.open_should_fail:
            return
        self.opened.append(role)
        self.control[spec] = True
        self.probe[spec] = True


def _module(backend: FakeSshBackend) -> hpc_session_lib.SessionModule:
    cfg = hpc_session_lib.SessionConfig(
        user="alice",
        login_host="wm2-login.pku.edu.cn",
        data_host="wm2-data.pku.edu.cn",
        login_probe_token="wm2-login",
        data_probe_token="wm2-data",
        control_persist="24h",
        control_path="/tmp/cm/%r@%h:%p",
        control_dir="/tmp/cm",
        tcp_port=22,
        config_path=None,
        state_dir="/tmp/state",
        totp_seed_file="/tmp/state/totp_seed",
        otp_timing_path="/tmp/state/otp_timing.json",
        scripts_dir=SCRIPTS_DIR,
        powershell_exe="/bin/false",
    )
    return hpc_session_lib.SessionModule(cfg, backend)


class ClassifyStatusTests(unittest.TestCase):
    def test_healthy(self) -> None:
        self.assertEqual(
            hpc_session_lib.classify_status(True, True),
            hpc_session_lib.SessionState.HEALTHY,
        )

    def test_stale(self) -> None:
        self.assertEqual(
            hpc_session_lib.classify_status(True, False),
            hpc_session_lib.SessionState.STALE,
        )

    def test_missing(self) -> None:
        self.assertEqual(
            hpc_session_lib.classify_status(False, False),
            hpc_session_lib.SessionState.MISSING,
        )


class RoleStatusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = FakeSshBackend()
        self.module = _module(self.backend)
        self.data_spec = self.module.config.data_spec
        self.login_spec = self.module.config.login_spec

    def test_healthy_classification(self) -> None:
        self.backend.control[self.data_spec] = True
        self.backend.probe[self.data_spec] = True
        status = self.module.role_status("Data")
        self.assertEqual(status.state, hpc_session_lib.SessionState.HEALTHY)
        self.assertTrue(status.control_ok)
        self.assertTrue(status.probe_ok)

    def test_stale_classification(self) -> None:
        self.backend.control[self.login_spec] = True
        self.backend.probe[self.login_spec] = False
        status = self.module.role_status("Login")
        self.assertEqual(status.state, hpc_session_lib.SessionState.STALE)

    def test_missing_classification(self) -> None:
        status = self.module.role_status("Data")
        self.assertEqual(status.state, hpc_session_lib.SessionState.MISSING)


class EnsureRoleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.backend = FakeSshBackend()
        self.module = _module(self.backend)
        self.data_spec = self.module.config.data_spec
        self.login_spec = self.module.config.login_spec

    def test_ensure_skips_healthy_role(self) -> None:
        self.backend.control[self.data_spec] = True
        self.backend.probe[self.data_spec] = True
        self.module.ensure_role("Data")
        self.assertEqual(self.backend.opened, [])

    def test_ensure_rebuilds_stale_role(self) -> None:
        self.backend.control[self.data_spec] = True
        self.backend.probe[self.data_spec] = False
        self.module.ensure_role("Data")
        self.assertEqual(self.backend.opened, ["Data"])

    def test_ensure_rebuilds_missing_role(self) -> None:
        self.module.ensure_role("Login")
        self.assertEqual(self.backend.opened, ["Login"])

    def test_ensure_one_does_not_touch_other_role(self) -> None:
        self.backend.control[self.login_spec] = True
        self.backend.probe[self.login_spec] = False
        self.module.ensure_role("Data")
        self.assertEqual(self.backend.opened, ["Data"])

    def test_ensure_both_requires_both_healthy(self) -> None:
        self.backend.control[self.data_spec] = True
        self.backend.probe[self.data_spec] = True
        self.backend.control[self.login_spec] = True
        self.backend.probe[self.login_spec] = False
        self.module.ensure_both()
        self.assertEqual(self.backend.opened, ["Login"])

    def test_ensure_both_skips_when_already_healthy(self) -> None:
        self.backend.control[self.data_spec] = True
        self.backend.probe[self.data_spec] = True
        self.backend.control[self.login_spec] = True
        self.backend.probe[self.login_spec] = True
        self.module.ensure_both()
        self.assertEqual(self.backend.opened, [])

    def test_ensure_raises_when_rebuild_fails(self) -> None:
        self.backend.open_should_fail.add("Data")
        with self.assertRaises(RuntimeError):
            self.module.ensure_role("Data")


class CloseTests(unittest.TestCase):
    def test_close_exits_both_specs(self) -> None:
        backend = FakeSshBackend()
        module = _module(backend)
        module.close()
        self.assertEqual(
            backend.exited,
            [module.config.data_spec, module.config.login_spec],
        )


if __name__ == "__main__":
    unittest.main()
