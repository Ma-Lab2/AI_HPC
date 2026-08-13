#!/usr/bin/env python3
"""Unit tests for scripts/hpc_network_path_lib.py (injected fake TCP / adapter facts)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_network_path_lib as np  # noqa: E402

TcpConnect = Callable[[str, int, float], bytes | None]


def _fake_connect(mapping: dict[tuple[str, int], bytes | None]) -> TcpConnect:
    def connect(host: str, port: int, timeout_sec: float) -> bytes | None:
        return mapping.get((host, port))

    return connect


class BannerIdentTests(unittest.TestCase):
    def test_ssh_prefix_passes(self) -> None:
        self.assertTrue(np.banner_ident_ok(b"SSH-2.0-OpenSSH_8.9\r\n"))
        self.assertTrue(np.banner_ident_ok(b"SSH-1.99-old\r\n"))

    def test_empty_ident_fails(self) -> None:
        self.assertFalse(np.banner_ident_ok(b""))

    def test_garbage_ident_fails(self) -> None:
        self.assertFalse(np.banner_ident_ok(b"HTTP/1.1 403 Forbidden\r\n"))

    def test_tcp_connect_failure_counts_as_down(self) -> None:
        connect = _fake_connect({})
        self.assertFalse(
            np.probe_endpoint_banner(
                "login.example", "10.0.0.1", port=22, timeout_sec=4, connect=connect
            )
        )


class EndpointProbeTests(unittest.TestCase):
    def test_ip_first_then_hostname(self) -> None:
        calls: list[tuple[str, int, float]] = []

        def connect(host: str, port: int, timeout_sec: float) -> bytes | None:
            calls.append((host, port, timeout_sec))
            if host == "10.0.0.1":
                return None
            if host == "login.example":
                return b"SSH-2.0-test\r\n"
            return None

        ok = np.probe_endpoint_banner(
            "login.example", "10.0.0.1", port=22, timeout_sec=4, connect=connect
        )
        self.assertTrue(ok)
        self.assertEqual(calls[0][0], "10.0.0.1")
        self.assertEqual(calls[1][0], "login.example")

    def test_skips_blank_ip(self) -> None:
        calls: list[str] = []

        def connect(host: str, port: int, timeout_sec: float) -> bytes | None:
            calls.append(host)
            return b"SSH-2.0-test\r\n"

        self.assertTrue(
            np.probe_endpoint_banner(
                "login.example", "", port=22, timeout_sec=4, connect=connect
            )
        )
        self.assertEqual(calls, ["login.example"])


class PathProbeTests(unittest.TestCase):
    def test_both_endpoints_must_pass(self) -> None:
        connect = _fake_connect(
            {
                ("10.0.0.1", 22): b"SSH-2.0-login\r\n",
                ("10.0.0.2", 22): None,
                ("data.example", 22): None,
            }
        )
        result = np.probe_path(
            login_host="login.example",
            login_ip="10.0.0.1",
            data_host="data.example",
            data_ip="10.0.0.2",
            port=22,
            timeout_sec=4,
            connect=connect,
        )
        self.assertTrue(result.login.ok)
        self.assertFalse(result.data.ok)
        self.assertFalse(result.path_up)

    def test_path_up_when_both_banners_pass(self) -> None:
        connect = _fake_connect(
            {
                ("10.0.0.1", 22): b"SSH-2.0-login\r\n",
                ("10.0.0.2", 22): b"SSH-2.0-data\r\n",
            }
        )
        result = np.probe_path(
            login_host="login.example",
            login_ip="10.0.0.1",
            data_host="data.example",
            data_ip="10.0.0.2",
            port=22,
            timeout_sec=4,
            connect=connect,
        )
        self.assertTrue(result.path_up)


class ClassificationTests(unittest.TestCase):
    def test_no_ivanti_is_no_campus_path(self) -> None:
        reason = np.classify_failure(
            adapter_facts=np.AdapterFacts(ivanti_up=False),
            repair_needs_elevation=False,
        )
        self.assertEqual(reason, np.NetworkFailureReason.NO_CAMPUS_PATH)

    def test_ivanti_up_and_banners_down_is_vpn_expired(self) -> None:
        reason = np.classify_failure(
            adapter_facts=np.AdapterFacts(ivanti_up=True),
            repair_needs_elevation=False,
        )
        self.assertEqual(reason, np.NetworkFailureReason.VPN_EXPIRED)

    def test_repair_needs_elevation_wins(self) -> None:
        reason = np.classify_failure(
            adapter_facts=np.AdapterFacts(ivanti_up=True),
            repair_needs_elevation=True,
        )
        self.assertEqual(reason, np.NetworkFailureReason.NEEDS_ELEVATION)

    def test_module_classify_uses_injected_adapter_facts(self) -> None:
        cfg = np.NetworkPathConfig(
            login_host="login.example",
            data_host="data.example",
            login_ip="10.0.0.1",
            data_ip="10.0.0.2",
            tcp_port=22,
            banner_timeout_sec=4,
        )
        module = np.NetworkPathModule(
            cfg,
            connect=_fake_connect({}),
            adapter_facts_provider=lambda: np.AdapterFacts(ivanti_up=True),
        )
        self.assertEqual(
            module.classify(repair_needs_elevation=False),
            np.NetworkFailureReason.VPN_EXPIRED,
        )


if __name__ == "__main__":
    unittest.main()
