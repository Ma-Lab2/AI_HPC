#!/usr/bin/env python3
"""Unit tests for scripts/hpc_ssh_kernel.py (injected fake OpenSSH)."""

from __future__ import annotations

import socket
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_ssh_kernel  # noqa: E402


@dataclass
class FakeRunResult:
    argv: list[str]
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


class FakeRunner:
    def __init__(self, responses: list[FakeRunResult] | None = None) -> None:
        self.calls: list[list[str]] = []
        self._responses = list(responses or [])
        self._index = 0

    def __call__(self, argv: Sequence[str]) -> FakeRunResult:
        args = list(argv)
        self.calls.append(args)
        if self._index < len(self._responses):
            result = self._responses[self._index]
            self._index += 1
            return FakeRunResult(argv=args, returncode=result.returncode, stdout=result.stdout, stderr=result.stderr)
        return FakeRunResult(argv=args)


def _kernel(
    *,
    tcp_port: int = 22,
    runner: FakeRunner | None = None,
) -> hpc_ssh_kernel.SshControlKernel:
    config = hpc_ssh_kernel.KernelConfig(
        user="alice",
        control_persist="24h",
        control_path="/tmp/cm/%r@%h:%p",
        control_dir="/tmp/cm",
        tcp_port=tcp_port,
    )
    return hpc_ssh_kernel.SshControlKernel(config, runner=runner)


class OptionVectorTests(unittest.TestCase):
    def test_includes_auth_control_and_keepalive_options(self) -> None:
        opts = _kernel().option_vector
        joined = " ".join(opts)
        self.assertIn("PreferredAuthentications=keyboard-interactive,password", joined)
        self.assertIn("PubkeyAuthentication=no", joined)
        self.assertIn("ControlMaster=auto", joined)
        self.assertIn("ControlPersist=24h", joined)
        self.assertIn("ControlPath=/tmp/cm/%r@%h:%p", joined)
        self.assertIn("ServerAliveInterval=60", joined)
        self.assertIn("ServerAliveCountMax=3", joined)
        self.assertIn("TCPKeepAlive=yes", joined)

    def test_includes_configured_tcp_port(self) -> None:
        opts = _kernel(tcp_port=2222).option_vector
        port_index = opts.index("-p")
        self.assertEqual(opts[port_index + 1], "2222")

    def test_default_port_is_22(self) -> None:
        opts = _kernel().option_vector
        port_index = opts.index("-p")
        self.assertEqual(opts[port_index + 1], "22")

    def test_scp_option_vector_uses_uppercase_port_and_shared_control_options(self) -> None:
        for port in (22, 2222):
            with self.subTest(port=port):
                kernel = _kernel(tcp_port=port)
                ssh_opts = kernel.option_vector
                scp_opts = kernel.scp_option_vector
                self.assertEqual(scp_opts, hpc_ssh_kernel.scp_option_vector(kernel.config))
                self.assertNotIn("-p", scp_opts)
                self.assertNotIn("-P", ssh_opts)
                self.assertEqual(scp_opts[scp_opts.index("-P") + 1], str(port))
                self.assertEqual(scp_opts[:-2], ssh_opts[:-2])

    def test_scp_option_vector_returns_defensive_copy(self) -> None:
        kernel = _kernel(tcp_port=2222)
        first = kernel.scp_option_vector
        first.append("-v")
        self.assertNotIn("-v", kernel.scp_option_vector)


class ProbePredicateTests(unittest.TestCase):
    def test_passes_on_stdout_marker_and_token(self) -> None:
        stdout = "__hpc_probe_ok__\nwm2-data\n"
        self.assertTrue(
            hpc_ssh_kernel.probe_passed(
                0, stdout, "", hpc_ssh_kernel.PROBE_MARKER, "wm2-data"
            )
        )

    def test_fails_when_token_only_on_stderr(self) -> None:
        self.assertFalse(
            hpc_ssh_kernel.probe_passed(
                0,
                "__hpc_probe_ok__\n",
                "wm2-data\n",
                hpc_ssh_kernel.PROBE_MARKER,
                "wm2-data",
            )
        )

    def test_fails_on_nonzero_rc(self) -> None:
        self.assertFalse(
            hpc_ssh_kernel.probe_passed(
                1,
                "__hpc_probe_ok__\nwm2-data\n",
                "",
                hpc_ssh_kernel.PROBE_MARKER,
                "wm2-data",
            )
        )

    def test_fails_when_marker_missing(self) -> None:
        self.assertFalse(
            hpc_ssh_kernel.probe_passed(
                0, "wm2-data\n", "", hpc_ssh_kernel.PROBE_MARKER, "wm2-data"
            )
        )


class ControlPlaneTests(unittest.TestCase):
    def test_control_check_invokes_ssh_o_check(self) -> None:
        runner = FakeRunner([FakeRunResult(argv=[], returncode=0)])
        kernel = _kernel(runner=runner)
        self.assertTrue(kernel.control_check("alice@host.example"))
        self.assertEqual(runner.calls[0][0], "ssh")
        self.assertIn("-O", runner.calls[0])
        self.assertIn("check", runner.calls[0])
        self.assertEqual(runner.calls[0][-1], "alice@host.example")

    def test_control_check_false_on_failure(self) -> None:
        runner = FakeRunner([FakeRunResult(argv=[], returncode=1)])
        kernel = _kernel(runner=runner)
        self.assertFalse(kernel.control_check("alice@host.example"))

    def test_remote_probe_invokes_timeout_ssh_with_marker_command(self) -> None:
        runner = FakeRunner(
            [FakeRunResult(argv=[], returncode=0, stdout="__hpc_probe_ok__\nwm2-data\n")]
        )
        kernel = _kernel(runner=runner)
        self.assertTrue(kernel.remote_probe("alice@host.example", "wm2-data"))
        cmd = runner.calls[0]
        self.assertEqual(cmd[0], "timeout")
        self.assertEqual(cmd[1], "15")
        self.assertEqual(cmd[2], "ssh")
        self.assertIn("echo __hpc_probe_ok__; hostname", cmd[-1])

    def test_remote_probe_fails_when_token_only_on_stderr(self) -> None:
        runner = FakeRunner(
            [FakeRunResult(argv=[], returncode=0, stdout="__hpc_probe_ok__\n", stderr="wm2-data\n")]
        )
        kernel = _kernel(runner=runner)
        self.assertFalse(kernel.remote_probe("alice@host.example", "wm2-data"))

    def test_exit_master_invokes_ssh_o_exit(self) -> None:
        runner = FakeRunner([FakeRunResult(argv=[], returncode=0)])
        kernel = _kernel(runner=runner)
        kernel.exit_master("alice@host.example")
        self.assertIn("-O", runner.calls[0])
        self.assertIn("exit", runner.calls[0])


class SocketPathTests(unittest.TestCase):
    def test_stale_socket_path_uses_configured_port_not_22_literal(self) -> None:
        config = hpc_ssh_kernel.KernelConfig(
            user="alice",
            control_persist="24h",
            control_path="/tmp/cm/%r@%h:%p",
            control_dir="/tmp/cm",
            tcp_port=2222,
        )
        path = hpc_ssh_kernel.socket_path_for(config, "wm2-data.pku.edu.cn")
        self.assertEqual(path, Path("/tmp/cm/alice@wm2-data.pku.edu.cn:2222"))

    def test_remove_stale_socket_unlinks_when_socket_present_and_control_down(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            control_dir = Path(tmp)
            sock = control_dir / "alice@host.example:2222"
            unix_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            unix_sock.bind(str(sock))
            unix_sock.close()
            config = hpc_ssh_kernel.KernelConfig(
                user="alice",
                control_persist="24h",
                control_path=str(control_dir / "%r@%h:%p"),
                control_dir=str(control_dir),
                tcp_port=2222,
            )

            def runner(argv: Sequence[str]) -> FakeRunResult:
                return FakeRunResult(argv=list(argv), returncode=1)

            kernel = hpc_ssh_kernel.SshControlKernel(config, runner=runner)
            kernel.remove_stale_socket("host.example", "alice@host.example")
            self.assertFalse(sock.exists())

    def test_remove_stale_socket_skips_when_control_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            control_dir = Path(tmp)
            sock = control_dir / "alice@host.example:22"
            unix_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            unix_sock.bind(str(sock))
            unix_sock.close()
            config = hpc_ssh_kernel.KernelConfig(
                user="alice",
                control_persist="24h",
                control_path=str(control_dir / "%r@%h:%p"),
                control_dir=str(control_dir),
                tcp_port=22,
            )

            def runner(argv: Sequence[str]) -> FakeRunResult:
                return FakeRunResult(argv=list(argv), returncode=0)

            kernel = hpc_ssh_kernel.SshControlKernel(config, runner=runner)
            kernel.remove_stale_socket("host.example", "alice@host.example")
            self.assertTrue(sock.exists())


class KernelConfigFromMappingTests(unittest.TestCase):
    def test_reads_tcp_port_default_22(self) -> None:
        cfg = hpc_ssh_kernel.kernel_config_from_mapping(
            {
                "user": "alice",
                "control_persist": "24h",
            }
        )
        self.assertEqual(cfg.tcp_port, 22)

    def test_reads_tcp_port_from_config(self) -> None:
        cfg = hpc_ssh_kernel.kernel_config_from_mapping(
            {"user": "alice", "hpc_tcp_port": 2222}
        )
        self.assertEqual(cfg.tcp_port, 2222)


if __name__ == "__main__":
    unittest.main()
