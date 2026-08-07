#!/usr/bin/env python3
"""Open an SSH ControlMaster, auto-answering password and optional TOTP prompts.

The password is received through HPC_SSH_PASSWORD and removed from the process
environment before ssh is started. Password prompts may repeat after a failed
OTP; the helper auto-fills up to a small limit.

OTP behavior (D5):
- If HPC_TOTP_SEED_FILE (or default ~/.local/share/AI_HPC/totp_seed) exists,
  generate TOTP automatically (wait for next 30s window when <3s remain).
- Else if HPC_SSH_OTP is set, submit that code once.
- Else fall back to interactive stdin (TTY required).
"""

from __future__ import annotations

import argparse
import os
import pty
import re
import select
import subprocess
import sys
import termios
import time
import tty
from pathlib import Path

PASSWORD_PROMPT = re.compile(rb"password[^\r\n:]*:\s*$", re.IGNORECASE)
VERIFICATION_PROMPT = re.compile(rb"verification code", re.IGNORECASE)
OTP_FAIL = re.compile(rb"OTP Verification Fail", re.IGNORECASE)
MAX_PASSWORD_RETRIES = 3
MAX_OTP_AUTO_RETRIES = 3
SELECT_TIMEOUT_SEC = 0.05
WAIT_HEARTBEAT_SEC = 1.0
DEFAULT_SEED_PATH = Path.home() / ".local" / "share" / "AI_HPC" / "totp_seed"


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


def ssh_base_options(control_path: str, persist: str) -> list[str]:
    return [
        "-o",
        "PreferredAuthentications=keyboard-interactive,password",
        "-o",
        "PubkeyAuthentication=no",
        "-o",
        "ControlMaster=auto",
        "-o",
        f"ControlPersist={persist}",
        "-o",
        f"ControlPath={control_path}",
        "-o",
        "ServerAliveInterval=60",
        "-o",
        "ServerAliveCountMax=3",
        "-o",
        "TCPKeepAlive=yes",
    ]


def run_post_connect_probe(
    spec: str,
    control_path: str,
    persist: str,
    marker: str,
    host_token: str,
) -> int:
    remote_cmd = f"echo {marker}; hostname"
    command = [
        "ssh",
        *ssh_base_options(control_path, persist),
        spec,
        remote_cmd,
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1
    output = f"{result.stdout}\n{result.stderr}"
    if result.returncode != 0:
        return result.returncode
    if marker not in output or host_token not in output:
        return 1
    return 0


def _load_totp_module():
    scripts_dir = Path(__file__).resolve().parent
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        import hpc_totp  # type: ignore

        return hpc_totp
    except ImportError:
        return None


def read_totp_secret() -> str | None:
    hpc_totp = _load_totp_module()
    if hpc_totp is None:
        return None
    seed_file = os.environ.get("HPC_TOTP_SEED_FILE", "").strip()
    path = Path(seed_file) if seed_file else DEFAULT_SEED_PATH
    return hpc_totp.read_seed_file(path)


def generate_auto_otp(secret: str | None, static_otp: str | None) -> str | None:
    """Return an OTP code to auto-submit, or None for interactive input."""
    if secret:
        hpc_totp = _load_totp_module()
        if hpc_totp is None:
            raise SystemExit("hpc_totp.py missing but TOTP seed is configured")
        code, waited = hpc_totp.generate_totp_with_boundary_wait(secret)
        if waited > 0:
            write_status(
                f"\r\n[HPC] TOTP window boundary: waited {waited:.2f}s\r\n".encode()
            )
        return code
    if static_otp:
        return static_otp.strip()
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--control-path", required=True)
    parser.add_argument("--persist", default="24h")
    parser.add_argument("--host-label", default="")
    parser.add_argument("--probe-marker", default="")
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
    password = os.environ.pop("HPC_SSH_PASSWORD", None)
    if not password:
        raise SystemExit("HPC_SSH_PASSWORD was not provided")
    if args.max_password_retries < 1:
        raise SystemExit("max-password-retries must be at least 1")

    totp_secret = read_totp_secret()
    static_otp = os.environ.pop("HPC_SSH_OTP", None)
    auto_otp_enabled = bool(totp_secret or static_otp)
    if auto_otp_enabled:
        write_status(b"[HPC] TOTP auto-fill enabled\r\n")
    elif not sys.stdin.isatty():
        raise SystemExit(
            "No TOTP seed and stdin is not a TTY; cannot prompt for OTP. "
            "Store a seed at ~/.local/share/AI_HPC/totp_seed (mode 600)."
        )

    command = ["ssh", *ssh_base_options(args.control_path, args.persist), "-MNf", args.spec]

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
                        os.write(master_fd, password.encode("utf-8") + b"\r")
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
                    code = generate_auto_otp(totp_secret, static_otp)
                    if not code:
                        raise SystemExit("TOTP auto-fill enabled but no code available")
                    # Same line ending as manual TTY Enter (\r) on the PTY.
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
        password = ""

    _, status = os.waitpid(child_pid, 0)
    exit_code = os.waitstatus_to_exitcode(status)
    if otp_submitted_ms is not None and not otp_feedback_sent and exit_code == 0:
        append_timing_event("otp_feedback")
        otp_feedback_sent = True
    if exit_code != 0:
        return exit_code

    if args.probe_marker and args.probe_host_token:
        write_status(b"[HPC] Running connection check...\r\n")
        probe_code = run_post_connect_probe(
            args.spec,
            args.control_path,
            args.persist,
            args.probe_marker,
            args.probe_host_token,
        )
        if probe_code != 0:
            time.sleep(0.15)
            probe_code = run_post_connect_probe(
                args.spec,
                args.control_path,
                args.persist,
                args.probe_marker,
                args.probe_host_token,
            )
        if probe_code != 0:
            return probe_code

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
