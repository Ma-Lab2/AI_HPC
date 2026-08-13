#!/usr/bin/env python3
"""Open an SSH ControlMaster, auto-answering password and optional TOTP prompts.

Portal password and TOTP codes are retrieved from the credentials module when
ssh shows keyboard-interactive prompts. When no TOTP seed is configured, OTP
falls back to interactive stdin (TTY required).
"""

from __future__ import annotations

import argparse
import os
import pty
import re
import select
import sys
import termios
import time
import tty
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import hpc_credentials_lib  # noqa: E402
import hpc_ssh_kernel  # noqa: E402

PASSWORD_PROMPT = re.compile(rb"password[^\r\n:]*:\s*$", re.IGNORECASE)
VERIFICATION_PROMPT = re.compile(rb"verification code", re.IGNORECASE)
OTP_FAIL = re.compile(rb"OTP Verification Fail", re.IGNORECASE)
MAX_PASSWORD_RETRIES = 3
MAX_OTP_AUTO_RETRIES = 3
SELECT_TIMEOUT_SEC = 0.05
WAIT_HEARTBEAT_SEC = 1.0


def append_timing_event(event: str, **fields: object) -> None:
    path = os.environ.get("HPC_OTP_TIMING_PATH")
    if not path:
        return
    import json

    entry: dict[str, object] = {
        "event": event,
        "unix_ms": int(time.time() * 1000),
    }
    entry.update(fields)
    events: list[dict[str, object]] = []
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
            if isinstance(loaded, list):
                events = loaded
            elif isinstance(loaded, dict) and isinstance(loaded.get("events"), list):
                events = loaded["events"]
        except (OSError, json.JSONDecodeError):
            events = []
    events.append(entry)
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(events, handle, indent=2)


def write_status(message: bytes) -> None:
    os.write(sys.stdout.fileno(), message)
    sys.stdout.flush()


def load_kernel_from_args(args: argparse.Namespace) -> hpc_ssh_kernel.SshControlKernel:
    return hpc_ssh_kernel.load_kernel(
        args.config, control_dir=os.environ.get("HPC_CONTROL_DIR")
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--host-label", default="")
    parser.add_argument("--probe-host-token", default="")
    parser.add_argument(
        "--max-password-retries",
        type=int,
        default=MAX_PASSWORD_RETRIES,
        help="Maximum number of password prompts to auto-fill.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    credentials = hpc_credentials_lib.load_credentials_module(config_path=args.config)
    kernel = load_kernel_from_args(args)
    if args.max_password_retries < 1:
        raise SystemExit("max-password-retries must be at least 1")

    auto_otp_enabled = credentials.totp_auto_fill_available()
    if auto_otp_enabled:
        write_status(b"[HPC] TOTP auto-fill enabled\r\n")
    elif not sys.stdin.isatty():
        raise SystemExit(
            "No TOTP seed and stdin is not a TTY; cannot prompt for OTP. "
            "Store a seed at ~/.local/share/AI_HPC/totp_seed (mode 600)."
        )

    command = ["ssh", *kernel.option_vector, "-MNf", args.spec]

    child_pid, master_fd = pty.fork()
    if child_pid == 0:
        os.execvp(command[0], command)

    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    use_terminal_mode = sys.stdin.isatty() and not auto_otp_enabled
    original_terminal = termios.tcgetattr(stdin_fd) if use_terminal_mode else None
    password_attempts = 0
    prompt_buffer = b""
    verification_seen = False
    otp_auto_count = 0
    otp_pending = False
    otp_submitted_ms: int | None = None
    otp_feedback_sent = False
    last_wait_notice = 0.0

    try:
        if use_terminal_mode:
            tty.setraw(stdin_fd)
        while True:
            readable, _, _ = select.select([master_fd, stdin_fd], [], [], SELECT_TIMEOUT_SEC)
            if master_fd in readable:
                try:
                    data = os.read(master_fd, 4096)
                except OSError:
                    data = b""
                if not data:
                    break
                os.write(stdout_fd, data)
                sys.stdout.flush()
                prompt_buffer = (prompt_buffer + data)[-4096:]

                if otp_pending and OTP_FAIL.search(prompt_buffer):
                    write_status(
                        b"\r\n[HPC] OTP rejected by server; will retry if prompted.\r\n"
                    )
                    otp_pending = False
                    otp_feedback_sent = False
                    otp_submitted_ms = None
                    prompt_buffer = b""
                    continue

                if VERIFICATION_PROMPT.search(prompt_buffer):
                    verification_seen = True
                if otp_pending and otp_submitted_ms is not None and not otp_feedback_sent:
                    if not OTP_FAIL.search(prompt_buffer):
                        otp_feedback_sent = True
                        otp_pending = False
                        append_timing_event("otp_feedback")
                        write_status(
                            b"\r\n[HPC] OTP accepted, establishing session...\r\n",
                        )
                if PASSWORD_PROMPT.search(prompt_buffer):
                    if password_attempts < args.max_password_retries:
                        try:
                            password = credentials.retrieve_portal_password()
                        except (
                            hpc_credentials_lib.PasswordMissingError,
                            hpc_credentials_lib.PasswordEmptyError,
                        ) as exc:
                            raise SystemExit(str(exc)) from exc
                        os.write(master_fd, password.encode("utf-8") + b"\r")
                        password = ""
                        password_attempts += 1
                        prompt_buffer = b""
                        verification_seen = False
                    elif password_attempts == args.max_password_retries:
                        write_status(
                            b"\r\n[HPC] Password prompt limit reached. "
                            b"Type the portal password manually if prompted again.\r\n",
                        )
                        password_attempts += 1
                        prompt_buffer = b""
                if (
                    verification_seen
                    and auto_otp_enabled
                    and otp_auto_count < MAX_OTP_AUTO_RETRIES
                    and not otp_pending
                ):
                    time.sleep(0.15)
                    try:
                        code, waited = credentials.generate_totp_code()
                    except (
                        hpc_credentials_lib.TotpSeedMissingError,
                        hpc_credentials_lib.TotpSeedInvalidError,
                    ) as exc:
                        raise SystemExit(str(exc)) from exc
                    if waited > 0:
                        write_status(
                            f"\r\n[HPC] TOTP window boundary: waited {waited:.2f}s\r\n".encode()
                        )
                    os.write(master_fd, code.encode("utf-8") + b"\r")
                    otp_auto_count += 1
                    otp_pending = True
                    otp_submitted_ms = int(time.time() * 1000)
                    append_timing_event(
                        "otp_submitted", mode="auto", attempt=otp_auto_count
                    )
                    write_status(
                        f"\r\n[HPC] Verifying OTP (auto attempt {otp_auto_count})...\r\n".encode()
                    )
                    verification_seen = False
                    prompt_buffer = b""
                    last_wait_notice = time.monotonic()
            if stdin_fd in readable and not auto_otp_enabled:
                user_input = os.read(stdin_fd, 1024)
                if not user_input:
                    break
                if verification_seen and (b"\r" in user_input or b"\n" in user_input):
                    otp_submitted_ms = int(time.time() * 1000)
                    otp_pending = True
                    append_timing_event("otp_submitted", mode="manual")
                    write_status(b"\r\n[HPC] Verifying OTP...\r\n")
                    verification_seen = False
                    last_wait_notice = time.monotonic()
                os.write(master_fd, user_input)
            elif otp_pending and otp_submitted_ms is not None and not otp_feedback_sent:
                now = time.monotonic()
                if now - last_wait_notice >= WAIT_HEARTBEAT_SEC:
                    write_status(b"[HPC] Waiting for server...\r\n")
                    last_wait_notice = now
    finally:
        if use_terminal_mode and original_terminal is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, original_terminal)
        os.close(master_fd)

    _, status = os.waitpid(child_pid, 0)
    exit_code = os.waitstatus_to_exitcode(status)
    if otp_submitted_ms is not None and not otp_feedback_sent and exit_code == 0:
        append_timing_event("otp_feedback")
        otp_feedback_sent = True
    if exit_code != 0:
        return exit_code

    if args.probe_host_token:
        write_status(b"[HPC] Running connection check...\r\n")
        probe_ok = kernel.remote_probe(args.spec, args.probe_host_token)
        if not probe_ok:
            time.sleep(0.15)
            probe_ok = kernel.remote_probe(args.spec, args.probe_host_token)
        if not probe_ok:
            return 1

        ready_ms = int(time.time() * 1000)
        host_ready_fields: dict[str, object] = {}
        if args.host_label:
            host_ready_fields["host"] = args.host_label
        if otp_submitted_ms is not None:
            host_ready_fields["o2_seconds"] = round(
                max(0.0, (ready_ms - otp_submitted_ms) / 1000.0),
                3,
            )
        append_timing_event("host_ready", **host_ready_fields)
        write_status(b"[HPC] Host ready.\r\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
