#!/usr/bin/env python3
"""Unit tests for scripts/hpc_credentials_lib.py (injected fake stores and clock)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_credentials_lib as cred  # noqa: E402
import hpc_totp  # noqa: E402

RFC6238_SECRET = "JBSWY3DPEHPK3PXP"


class FakePasswordStore:
    def __init__(self, *, configured: bool, password: str = "") -> None:
        self._configured = configured
        self._password = password
        self.stored_passwords: list[str] = []

    def is_configured(self) -> bool:
        return self._configured

    def retrieve(self) -> str:
        if not self._configured:
            raise cred.PasswordMissingError(
                "portal password not configured; {0}".format(cred.STORE_CREDENTIALS_HINT)
            )
        if not self._password:
            raise cred.PasswordEmptyError("portal password is empty")
        return self._password

    def store(self, password: str) -> None:
        if not password:
            raise cred.PasswordEmptyError("portal password is empty")
        self.stored_passwords.append(password)
        self._configured = True
        self._password = password


def _module(
  password_store: FakePasswordStore,
  *,
  seed: str | None = None,
  seed_error: Exception | None = None,
  now: float = 59.0,
) -> cred.CredentialsModule:
    clock_calls: list[float] = []

    def seed_reader() -> str:
        if seed_error is not None:
            raise seed_error
        return seed

    def now_fn() -> float:
        clock_calls.append(1)
        return now

    slept: list[float] = []

    def sleep_fn(seconds: float) -> None:
        slept.append(seconds)
        nonlocal now
        now += seconds

    module = cred.CredentialsModule(
        cred.CredentialsConfig(
            seed_file=Path("/tmp/fake/totp_seed"),
            powershell_exe="/bin/false",
        ),
        password_store,
        seed_reader=seed_reader,
        now_fn=now_fn,
        sleep_fn=sleep_fn,
    )
    module._test_slept = slept  # type: ignore[attr-defined]
    return module


class TotpFoldDeletionTests(unittest.TestCase):
    def test_totp_module_has_no_public_boundary_wait(self) -> None:
        self.assertFalse(hasattr(hpc_totp, "generate_totp_with_boundary_wait"))

    def test_totp_module_has_no_cli_entrypoint(self) -> None:
        self.assertFalse(hasattr(hpc_totp, "main"))


class PasswordStatusTests(unittest.TestCase):
    def test_missing_password_not_configured(self) -> None:
        module = _module(FakePasswordStore(configured=False))
        self.assertFalse(module.password_is_configured())

    def test_present_password_configured(self) -> None:
        module = _module(FakePasswordStore(configured=True, password="secret"))
        self.assertTrue(module.password_is_configured())

    def test_retrieve_present_password(self) -> None:
        module = _module(FakePasswordStore(configured=True, password="portal"))
        self.assertEqual(module.retrieve_portal_password(), "portal")

    def test_retrieve_missing_raises(self) -> None:
        module = _module(FakePasswordStore(configured=False))
        with self.assertRaises(cred.PasswordMissingError):
            module.retrieve_portal_password()

    def test_retrieve_empty_raises(self) -> None:
        module = _module(FakePasswordStore(configured=True, password=""))
        with self.assertRaises(cred.PasswordEmptyError):
            module.retrieve_portal_password()


class TotpStatusTests(unittest.TestCase):
    def test_seed_missing_status(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=None,
        )
        self.assertEqual(module.totp_seed_status(), cred.TotpSeedStatus.MISSING)
        self.assertFalse(module.totp_auto_fill_available())

    def test_seed_invalid_status(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed_error=ValueError("bad seed"),
        )
        self.assertEqual(module.totp_seed_status(), cred.TotpSeedStatus.INVALID)

    def test_seed_valid_status(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=RFC6238_SECRET,
        )
        self.assertEqual(module.totp_seed_status(), cred.TotpSeedStatus.VALID)
        self.assertTrue(module.totp_auto_fill_available())


class TotpGenerateTests(unittest.TestCase):
    def test_known_code_at_frozen_timestamp(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=RFC6238_SECRET,
            now=45.0,
        )
        code, waited = module.generate_totp_code()
        self.assertEqual(code, "996554")
        self.assertEqual(waited, 0.0)

    def test_generate_does_not_return_seed(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=RFC6238_SECRET,
            now=59.0,
        )
        code, _ = module.generate_totp_code()
        self.assertNotEqual(code, RFC6238_SECRET)
        self.assertEqual(len(code), 6)

    def test_missing_seed_generate_raises(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=None,
        )
        with self.assertRaises(cred.TotpSeedMissingError):
            module.generate_totp_code()

    def test_boundary_wait_uses_next_window(self) -> None:
        # T=28 -> 2s remain in 30s window (<3s threshold)
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=RFC6238_SECRET,
            now=28.0,
        )
        code, waited = module.generate_totp_code()
        self.assertGreater(waited, 0.0)
        self.assertEqual(code, "996554")

    def test_boundary_wait_advances_clock(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=RFC6238_SECRET,
            now=28.0,
        )
        module.generate_totp_code()
        self.assertTrue(module._test_slept)  # type: ignore[attr-defined]


    def test_generate_invalid_seed_raises(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed_error=ValueError("bad seed"),
        )
        with self.assertRaises(cred.TotpSeedInvalidError):
            module.generate_totp_code()


class StoreCredentialsTests(unittest.TestCase):
    def test_store_credentials_writes_password_and_seed(self) -> None:
        store = FakePasswordStore(configured=False)
        with tempfile.TemporaryDirectory() as tmp:
            seed_path = Path(tmp) / "totp_seed"
            module = cred.CredentialsModule(
                cred.CredentialsConfig(
                    seed_file=seed_path,
                    powershell_exe="/bin/false",
                ),
                store,
            )

            cred.store_credentials(
                module,
                is_interactive=lambda: True,
                read_password=lambda _prompt: "portal-secret",
                read_secret=lambda _prompt: RFC6238_SECRET,
            )

            self.assertEqual(store.stored_passwords, ["portal-secret"])
            self.assertTrue(module.password_is_configured())
            self.assertEqual(module.totp_seed_status(), cred.TotpSeedStatus.VALID)
            self.assertTrue(seed_path.is_file())

    def test_store_credentials_totp_prompt_names_freeotp_key(self) -> None:
        store = FakePasswordStore(configured=False)
        prompts: list[str] = []
        with tempfile.TemporaryDirectory() as tmp:
            seed_path = Path(tmp) / "totp_seed"
            module = cred.CredentialsModule(
                cred.CredentialsConfig(
                    seed_file=seed_path,
                    powershell_exe="/bin/false",
                ),
                store,
            )

            def read_secret(prompt: str) -> str:
                prompts.append(prompt)
                return RFC6238_SECRET

            cred.store_credentials(
                module,
                is_interactive=lambda: True,
                read_password=lambda _prompt: "portal-secret",
                read_secret=read_secret,
            )

        joined = " ".join(prompts)
        self.assertIn("FreeOTP+", joined)
        self.assertIn("金钥", joined)
        self.assertIn("6-digit", joined)

    def test_store_credentials_rejects_non_tty(self) -> None:
        module = _module(FakePasswordStore(configured=False), seed=None)
        with self.assertRaises(cred.NonInteractiveError):
            cred.store_credentials(
                module,
                is_interactive=lambda: False,
                read_password=lambda _prompt: "x",
                read_secret=lambda _prompt: RFC6238_SECRET,
            )

    def test_store_credentials_rejects_empty_password(self) -> None:
        module = _module(FakePasswordStore(configured=False), seed=None)
        with self.assertRaises(cred.PasswordEmptyError):
            cred.store_credentials(
                module,
                is_interactive=lambda: True,
                read_password=lambda _prompt: "",
                read_secret=lambda _prompt: RFC6238_SECRET,
            )

    def test_store_credentials_doctor_lines_after_store(self) -> None:
        store = FakePasswordStore(configured=False)
        with tempfile.TemporaryDirectory() as tmp:
            seed_path = Path(tmp) / "totp_seed"
            module = cred.CredentialsModule(
                cred.CredentialsConfig(
                    seed_file=seed_path,
                    powershell_exe="/bin/false",
                ),
                store,
            )
            cred.store_credentials(
                module,
                is_interactive=lambda: True,
                read_password=lambda _prompt: "portal-secret",
                read_secret=lambda _prompt: RFC6238_SECRET,
            )
            lines = module.format_doctor_lines()
            joined = "\n".join(lines)
            self.assertIn("DPAPI password: configured", joined)
            self.assertIn("TOTP seed: ok", joined)

    def test_missing_seed_message_points_to_store_credentials(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed=None,
        )
        with self.assertRaises(cred.TotpSeedMissingError) as ctx:
            module.generate_totp_code()
        self.assertIn("store-credentials", str(ctx.exception))

    def test_missing_password_message_points_to_store_credentials(self) -> None:
        module = _module(FakePasswordStore(configured=False), seed=None)
        with self.assertRaises(cred.PasswordMissingError) as ctx:
            module.retrieve_portal_password()
        self.assertIn("store-credentials", str(ctx.exception))


class DpapiPasswordStoreAdapterTests(unittest.TestCase):
    def test_retrieve_command_dotsources_password_store_ps1(self) -> None:
        commands: list[str] = []

        def fake_run(argv, **kwargs):
            command = argv[3]
            commands.append(command)
            if "Test-Path -LiteralPath" in command and "hpc_password.dpapi" in command:
                return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")
            if "Get-HpcPortalPasswordPlain" in command:
                return subprocess.CompletedProcess(
                    argv, 0, stdout="portal-secret\n", stderr=""
                )
            if "Copy-Item" in command:
                return subprocess.CompletedProcess(
                    argv, 0, stdout="C:\\Users\\fake\\AppData\\Local\\AI_HPC\\hpc_password_store.ps1\n", stderr=""
                )
            raise AssertionError("unexpected command: {0}".format(command))

        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            ps_exe = tmp.name
        try:
            store = cred.DpapiPasswordStore(ps_exe, run=fake_run)
            self.assertEqual(store.retrieve(), "portal-secret")
        finally:
            Path(ps_exe).unlink(missing_ok=True)

        configured_cmds = [
            c for c in commands if "hpc_password.dpapi" in c and "Test-Path" in c
        ]
        self.assertEqual(len(configured_cmds), 1)
        self.assertNotIn("Test-HpcPortalPasswordConfigured", configured_cmds[0])

        retrieve_cmds = [c for c in commands if "Get-HpcPortalPasswordPlain" in c]
        self.assertEqual(len(retrieve_cmds), 1)
        retrieve_cmd = retrieve_cmds[0]
        self.assertIn("hpc_password_store.ps1", retrieve_cmd)
        self.assertNotIn("SecureStringToBSTR", retrieve_cmd)

    def test_is_configured_uses_inline_test_path(self) -> None:
        commands: list[str] = []

        def fake_run(argv, **kwargs):
            command = argv[3]
            commands.append(command)
            if "Test-Path -LiteralPath" in command:
                return subprocess.CompletedProcess(argv, 0, stdout="true\n", stderr="")
            raise AssertionError("unexpected command: {0}".format(command))

        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            ps_exe = tmp.name
        try:
            store = cred.DpapiPasswordStore(ps_exe, run=fake_run)
            self.assertTrue(store.is_configured())
        finally:
            Path(ps_exe).unlink(missing_ok=True)

        self.assertEqual(len(commands), 1)
        self.assertIn("hpc_password.dpapi", commands[0])
        self.assertNotIn("Test-HpcPortalPasswordConfigured", commands[0])
        self.assertNotIn("Copy-Item", commands[0])

    def test_credentials_lib_has_no_inline_decrypt_script(self) -> None:
        text = (SCRIPTS_DIR / "hpc_credentials_lib.py").read_text(encoding="utf-8")
        self.assertNotIn("_DPAPI_DECRYPT_PS", text)
        self.assertNotIn("SecureStringToBSTR", text)


class DoctorLinesTests(unittest.TestCase):
    def test_doctor_lines_without_secrets(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="secret"),
            seed=RFC6238_SECRET,
        )
        lines = module.format_doctor_lines()
        joined = "\n".join(lines)
        self.assertIn("configured", joined)
        self.assertIn("ok", joined)
        self.assertNotIn("secret", joined)
        self.assertNotIn(RFC6238_SECRET, joined)

    def test_doctor_reports_missing_password(self) -> None:
        module = _module(FakePasswordStore(configured=False), seed=None)
        lines = module.format_doctor_lines()
        self.assertTrue(any("MISSING" in line for line in lines))

    def test_doctor_reports_invalid_seed(self) -> None:
        module = _module(
            FakePasswordStore(configured=True, password="x"),
            seed_error=ValueError("bad"),
        )
        lines = module.format_doctor_lines()
        self.assertTrue(any("INVALID" in line for line in lines))


if __name__ == "__main__":
    unittest.main()
