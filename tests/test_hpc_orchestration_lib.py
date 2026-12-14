#!/usr/bin/env python3
"""Unit tests for scripts/hpc_orchestration_lib.py (fake repair / payload / clock)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Callable, Sequence
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
CONFIGS_DIR = REPO_ROOT / "configs"
HPC_SH = REPO_ROOT / "scripts" / "hpc.sh"
sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_network_path_lib as np  # noqa: E402
import hpc_orchestration_lib as orch  # noqa: E402
import hpc_session_lib  # noqa: E402
import hpc_config_lib  # noqa: E402

from test_hpc_session_lib import FakeSshBackend  # noqa: E402

TcpConnect = Callable[[str, int, float], bytes | None]


class FakeClock:
    def __init__(self, on_sleep: Callable[[float], None] | None = None) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []
        self._on_sleep = on_sleep

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        if self._on_sleep is not None:
            self._on_sleep(seconds)


class FakeRepairAdapter:
    def __init__(
        self, outcomes: Sequence[orch.RepairOutcome] | None = None
    ) -> None:
        self.calls = 0
        self._outcomes = list(outcomes or [])

    def repair(self) -> orch.RepairOutcome:
        self.calls += 1
        if self._outcomes:
            return self._outcomes.pop(0)
        return orch.RepairOutcome(ok=True, needs_elevation=False)


class FakePayloadAdapter:
    def __init__(self) -> None:
        self.ssh_queue: list[orch.PayloadResult] = []
        self.put_queue: list[orch.PayloadResult] = []
        self.get_queue: list[orch.PayloadResult] = []
        self.ssh_calls: list[tuple[str, tuple[str, ...]]] = []
        self.put_calls: list[tuple[str, str, str, bool]] = []
        self.get_calls: list[tuple[str, str, str, bool]] = []
        self.on_ssh: Callable[[], None] | None = None

    def ssh(self, role: orch.Role, argv: Sequence[str]) -> orch.PayloadResult:
        if self.on_ssh is not None:
            self.on_ssh()
        self.ssh_calls.append((role, tuple(argv)))
        if self.ssh_queue:
            return self.ssh_queue.pop(0)
        return orch.PayloadResult(0, b"", b"")

    def put(
        self,
        role: orch.Role,
        local_path: str,
        remote_path: str,
        *,
        recursive: bool = False,
    ) -> orch.PayloadResult:
        self.put_calls.append((role, local_path, remote_path, recursive))
        if self.put_queue:
            return self.put_queue.pop(0)
        return orch.PayloadResult(0, b"", b"")

    def get(
        self,
        role: orch.Role,
        remote_path: str,
        local_path: str,
        *,
        recursive: bool = False,
    ) -> orch.PayloadResult:
        self.get_calls.append((role, remote_path, local_path, recursive))
        if self.get_queue:
            return self.get_queue.pop(0)
        return orch.PayloadResult(0, b"", b"")


def _gated_connect(gate: dict[str, bool]) -> TcpConnect:
    def connect(host: str, port: int, timeout_sec: float) -> bytes | None:
        del host, port, timeout_sec
        if gate["up"]:
            return b"SSH-2.0-test\r\n"
        return None

    return connect


def _session_cfg() -> hpc_session_lib.SessionConfig:
    return hpc_session_lib.SessionConfig(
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


def _network(
    gate: dict[str, bool], *, ivanti_up: bool = False
) -> np.NetworkPathModule:
    cfg = np.NetworkPathConfig(
        login_host="login.example",
        data_host="data.example",
        login_ip="10.0.0.1",
        data_ip="10.0.0.2",
        tcp_port=22,
        banner_timeout_sec=4,
    )
    return np.NetworkPathModule(
        cfg,
        connect=_gated_connect(gate),
        adapter_facts_provider=lambda: np.AdapterFacts(ivanti_up=ivanti_up),
    )


def _module(
    *,
    wait: bool = False,
    gate: dict[str, bool] | None = None,
    ivanti_up: bool = False,
    repair: FakeRepairAdapter | None = None,
    payload: FakePayloadAdapter | None = None,
    clock: FakeClock | None = None,
    backend: FakeSshBackend | None = None,
) -> tuple[orch.DailyOrchestration, dict[str, bool], FakeRepairAdapter, FakePayloadAdapter, FakeClock, FakeSshBackend]:
    path_gate = gate if gate is not None else {"up": True}
    repair = repair or FakeRepairAdapter()
    payload = payload or FakePayloadAdapter()
    clock = clock or FakeClock()
    backend = backend or FakeSshBackend()
    session = hpc_session_lib.SessionModule(_session_cfg(), backend)
    module = orch.DailyOrchestration(
        wait=wait,
        network=_network(path_gate, ivanti_up=ivanti_up),
        session=session,
        repair=repair,
        payload=payload,
        clock=clock,
        log=lambda _msg: None,
    )
    return module, path_gate, repair, payload, clock, backend


class OpenSshPayloadAdapterTests(unittest.TestCase):
    def test_scp_uses_uppercase_port_for_upload_and_download(self) -> None:
        for port in (22, 2222):
            with self.subTest(port=port):
                adapter = orch.OpenSshPayloadAdapter(replace(_session_cfg(), tcp_port=port))
                with mock.patch.object(orch, "_run_inherited", return_value=orch.PayloadResult(0, b"", b"")) as run:
                    adapter.put("Data", "local file", "/remote/file", recursive=True)
                    adapter.get("Data", "/remote/file", "local file")
                for call in run.call_args_list:
                    command = call.args[0]
                    self.assertEqual(command[0], "scp")
                    self.assertNotIn("-p", command)
                    self.assertEqual(command[command.index("-P") + 1], str(port))
                self.assertEqual(run.call_args_list[0].args[0][-3:],
                                 ["-r", "local file", "alice@wm2-data.pku.edu.cn:/remote/file"])
                self.assertEqual(run.call_args_list[1].args[0][-2:],
                                 ["alice@wm2-data.pku.edu.cn:/remote/file", "local file"])

    def test_ssh_keeps_lowercase_port_and_shared_control_options(self) -> None:
        adapter = orch.OpenSshPayloadAdapter(replace(_session_cfg(), tcp_port=2222))
        with mock.patch.object(orch, "_run_inherited", return_value=orch.PayloadResult(0, b"", b"")) as run:
            adapter.ssh("Login", ["hostname"])
        command = run.call_args.args[0]
        self.assertEqual(command[0], "ssh")
        self.assertNotIn("-P", command)
        self.assertEqual(command[command.index("-p") + 1], "2222")
        self.assertIn("ControlPath=/tmp/cm/%r@%h:%p", command)
        self.assertEqual(command[-2:], ["alice@wm2-login.pku.edu.cn", "hostname"])


class EnsureSessionTests(unittest.TestCase):
    def test_path_already_up_ensures_both_without_repair(self) -> None:
        module, _, repair, _, _, backend = _module()
        module.ensure_session()
        self.assertEqual(repair.calls, 0)
        self.assertEqual(set(backend.opened), {"Data", "Login"})

    def test_unprivileged_repair_then_probe_ok(self) -> None:
        gate = {"up": False}
        repair = FakeRepairAdapter(
            [orch.RepairOutcome(ok=True, needs_elevation=False)]
        )

        def flip(_seconds: float | None = None) -> None:
            del _seconds
            gate["up"] = True

        orig = repair.repair

        def repair_and_flip() -> orch.RepairOutcome:
            outcome = orig()
            gate["up"] = True
            return outcome

        repair.repair = repair_and_flip  # type: ignore[method-assign]
        module, _, _, _, _, backend = _module(gate=gate, repair=repair)
        module.ensure_session()
        self.assertEqual(repair.calls, 1)
        self.assertEqual(set(backend.opened), {"Data", "Login"})

    def test_needs_elevation_without_wait_raises(self) -> None:
        repair = FakeRepairAdapter(
            [orch.RepairOutcome(ok=False, needs_elevation=True)]
        )
        module, _, _, _, clock, _ = _module(
            wait=False, gate={"up": False}, repair=repair, ivanti_up=True
        )
        with self.assertRaises(orch.PathUnreachable) as ctx:
            module.ensure_session()
        self.assertEqual(ctx.exception.reason, np.NetworkFailureReason.NEEDS_ELEVATION)
        self.assertEqual(clock.sleeps, [])

    def test_no_campus_path_without_wait(self) -> None:
        repair = FakeRepairAdapter(
            [orch.RepairOutcome(ok=False, needs_elevation=False)]
        )
        module, _, _, _, _, _ = _module(
            gate={"up": False}, repair=repair, ivanti_up=False
        )
        with self.assertRaises(orch.PathUnreachable) as ctx:
            module.ensure_session()
        self.assertEqual(ctx.exception.reason, np.NetworkFailureReason.NO_CAMPUS_PATH)

    def test_vpn_expired_without_wait(self) -> None:
        repair = FakeRepairAdapter(
            [orch.RepairOutcome(ok=False, needs_elevation=False)]
        )
        module, _, _, _, _, _ = _module(
            gate={"up": False}, repair=repair, ivanti_up=True
        )
        with self.assertRaises(orch.PathUnreachable) as ctx:
            module.ensure_session()
        self.assertEqual(ctx.exception.reason, np.NetworkFailureReason.VPN_EXPIRED)

    def test_session_ensure_failure_is_structured(self) -> None:
        backend = FakeSshBackend()
        backend.open_should_fail.add("Data")
        backend.open_should_fail.add("Login")
        module, _, _, _, _, _ = _module(backend=backend)
        with self.assertRaises(orch.SessionEnsureFailed) as ctx:
            module.ensure_session()
        self.assertEqual(ctx.exception.scope, "both")


class WaitTests(unittest.TestCase):
    def test_wait_sleeps_then_succeeds_without_uac(self) -> None:
        gate = {"up": False}
        clock = FakeClock(on_sleep=lambda _sec: gate.__setitem__("up", True))
        repair = FakeRepairAdapter()
        module, _, _, _, _, _ = _module(
            wait=True, gate=gate, repair=repair, clock=clock
        )
        module.ensure_session()
        self.assertEqual(clock.sleeps, [orch.WAIT_INTERVAL_SEC])
        self.assertGreaterEqual(repair.calls, 1)

    def test_wait_timeout_raises_without_real_sleep(self) -> None:
        repair = FakeRepairAdapter()
        module, _, _, _, clock, _ = _module(
            wait=True, gate={"up": False}, repair=repair
        )
        with self.assertRaises(orch.PathUnreachable) as ctx:
            module.ensure_session()
        self.assertGreaterEqual(ctx.exception.elapsed_sec, orch.WAIT_MAX_SEC)
        self.assertTrue(clock.sleeps)
        self.assertTrue(all(s == orch.WAIT_INTERVAL_SEC for s in clock.sleeps))
        self.assertLessEqual(len(clock.sleeps), orch.WAIT_MAX_SEC // orch.WAIT_INTERVAL_SEC)

    def test_wait_loop_never_calls_elevated_repair(self) -> None:
        clock = FakeClock(on_sleep=lambda _sec: None)
        repair = FakeRepairAdapter(
            [orch.RepairOutcome(ok=False, needs_elevation=True)]
        )
        gate = {"up": False}
        clock = FakeClock(on_sleep=lambda _sec: gate.__setitem__("up", True))
        module, _, _, _, _, _ = _module(
            wait=True, gate=gate, repair=repair, clock=clock, ivanti_up=True
        )
        module.ensure_session()
        self.assertEqual(repair.calls, 1)


class PayloadRetryTests(unittest.TestCase):
    def test_ssh_success_does_not_retry(self) -> None:
        module, _, repair, payload, _, backend = _module()
        result = module.ssh("Login", ["echo", "ok"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(payload.ssh_calls, [("Login", ("echo", "ok"))])
        self.assertEqual(repair.calls, 0)
        self.assertEqual(backend.opened, ["Login"])

    def test_ssh_retries_once_then_returns_last_result(self) -> None:
        payload = FakePayloadAdapter()
        payload.ssh_queue = [
            orch.PayloadResult(7, b"a", b"e1"),
            orch.PayloadResult(7, b"b", b"e2"),
        ]
        module, _, repair, _, clock, _ = _module(payload=payload)
        result = module.ssh("Login", ["false"])
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout, b"b")
        self.assertEqual(len(payload.ssh_calls), 2)
        self.assertEqual(repair.calls, 0)
        self.assertEqual(clock.sleeps, [])

    def test_retry_path_up_never_waits(self) -> None:
        gate = {"up": True}
        payload = FakePayloadAdapter()
        payload.ssh_queue = [orch.PayloadResult(1, b"", b"fail")]
        payload.on_ssh = lambda: gate.__setitem__("up", False)
        repair = FakeRepairAdapter(
            [orch.RepairOutcome(ok=False, needs_elevation=False)]
        )
        module, _, _, _, clock, _ = _module(
            wait=True, gate=gate, payload=payload, repair=repair
        )
        with self.assertRaises(orch.PathUnreachable):
            module.ssh("Login", ["boom"])
        self.assertEqual(clock.sleeps, [])

    def test_nonzero_always_retries_without_classifying_payload(self) -> None:
        payload = FakePayloadAdapter()
        payload.ssh_queue = [
            orch.PayloadResult(1, b"usage error", b""),
            orch.PayloadResult(0, b"ok", b""),
        ]
        module, _, repair, _, _, _ = _module(payload=payload)
        result = module.ssh("Login", ["quota"])
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(payload.ssh_calls), 2)
        self.assertEqual(repair.calls, 0)

    def test_put_and_get_share_ssh_retry(self) -> None:
        payload = FakePayloadAdapter()
        payload.put_queue = [
            orch.PayloadResult(1, b"", b"x"),
            orch.PayloadResult(0, b"", b""),
        ]
        payload.get_queue = [
            orch.PayloadResult(2, b"", b"y"),
            orch.PayloadResult(0, b"", b""),
        ]
        module, _, _, _, _, _ = _module(payload=payload)
        put = module.put("Data", "/tmp/a", "/remote/a", recursive=False)
        get = module.get("Data", "/remote/b", "/tmp/b", recursive=True)
        self.assertEqual(put.returncode, 0)
        self.assertEqual(get.returncode, 0)
        self.assertEqual(len(payload.put_calls), 2)
        self.assertEqual(len(payload.get_calls), 2)
        self.assertTrue(payload.get_calls[0][3])

    def test_ssh_session_failure_is_role_scoped(self) -> None:
        backend = FakeSshBackend()
        backend.open_should_fail.add("Data")
        module, _, _, _, _, _ = _module(backend=backend)
        with self.assertRaises(orch.SessionEnsureFailed) as ctx:
            module.ssh("Data", ["true"])
        self.assertEqual(ctx.exception.scope, "Data")


class ElevationChannelTests(unittest.TestCase):
    def test_windows_repair_adapter_uses_execution_policy_bypass(self) -> None:
        text = (REPO_ROOT / "scripts" / "hpc_orchestration_lib.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("-ExecutionPolicy", text)
        self.assertIn("Bypass", text)
        self.assertIn('errors="replace"', text)

    def test_sentinel_is_structured_not_english(self) -> None:
        self.assertTrue(
            orch.repair_needs_elevation_from_output(
                "noise\nHPC_REPAIR_NEEDS_ELEVATION=1\n"
            )
        )
        self.assertFalse(
            orch.repair_needs_elevation_from_output(
                "Route add needs administrator. Run: repair-routes-elevated"
            )
        )

    def test_invoke_failure_without_fact_is_not_elevation(self) -> None:
        self.assertFalse(orch.repair_needs_elevation_from_output("boom"))


class CliAdapterWiringTests(unittest.TestCase):
    def test_hpc_sh_delegates_orchestration_and_drops_bash_wait(self) -> None:
        text = HPC_SH.read_text(encoding="utf-8")
        self.assertIn("hpc_orchestration_lib.py", text)
        self.assertNotIn("ensure_network()", text)
        self.assertNotIn("transport_ssh()", text)
        self.assertNotIn("transport_scp()", text)
        self.assertNotIn("grep -Eqi", text)
        self.assertNotIn("needs administrator", text)

    def test_hpc_sh_uses_dump_shell_not_json_get(self) -> None:
        text = HPC_SH.read_text(encoding="utf-8")
        self.assertIn("dump-shell", text)
        self.assertNotIn("json_get()", text)
        self.assertNotIn("json_get ", text)


class LoadDailyOrchestrationConfigTests(unittest.TestCase):
    def test_load_daily_orchestration_reads_config_once(self) -> None:
        example = CONFIGS_DIR / "hpc_ai_config.wm2.example.json"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write(example.read_text(encoding="utf-8"))
            config_path = f.name

        loads = {"count": 0}
        original = hpc_config_lib.load_config

        def counting_load(path: str | Path) -> dict:
            loads["count"] += 1
            return original(path)

        try:
            with mock.patch.object(
                hpc_config_lib, "load_config", side_effect=counting_load
            ):
                orch.load_daily_orchestration(
                    config_path,
                    wait=False,
                    cluster="wm2",
                    repo_root=REPO_ROOT,
                )
            self.assertEqual(loads["count"], 1)
        finally:
            os.unlink(config_path)

    def test_from_mapping_builds_network_and_session_from_same_mapping(self) -> None:
        cfg = json.loads(
            (CONFIGS_DIR / "hpc_ai_config.wm2.example.json").read_text(encoding="utf-8")
        )
        net_cfg = np.network_path_config_from_mapping(cfg)
        session_cfg = hpc_session_lib.session_config_from_mapping(cfg)
        self.assertEqual(net_cfg.login_ip, "203.0.113.10")
        self.assertEqual(net_cfg.data_ip, "203.0.113.11")
        self.assertEqual(session_cfg.user, cfg["user"])


if __name__ == "__main__":
    unittest.main()
