#!/usr/bin/env python3
"""Open an SSH ControlMaster, auto-answering password prompts.

The password is received through HPC_SSH_PASSWORD and removed from the process
environment before ssh is started. Password prompts may repeat after a failed
OTP; the helper auto-fills up to a small limit. OTP prompts remain interactive.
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

PASSWORD_PROMPT = re.compile(rb"password[^\r\n:]*:\s*$", re.IGNORECASE)
VERIFICATION_PROMPT = re.compile(rb"verification code", re.IGNORECASE)
MAX_PASSWORD_RETRIES = 3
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

    command = ["ssh", *ssh_base_options(args.control_path, args.persist), "-MNf", args.spec]

    child_pid, master_fd = pty.fork()
    if child_pid == 0:
        os.execvp(command[0], command)

    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()
    use_terminal_mode = sys.stdin.isatty()
    original_terminal = termios.tcgetattr(stdin_fd) if use_terminal_mode else None
    password_attempts = 0
    prompt_buffer = b""
    verification_seen = False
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
                if VERIFICATION_PROMPT.search(prompt_buffer):
                    verification_seen = True
                if otp_submitted_ms is not None and not otp_feedback_sent:
                    otp_feedback_sent = True
                    append_timing_event("otp_feedback")
                    write_status(
                        b"\r\n[HPC] OTP accepted, establishing session...\r\n",
                    )
                if PASSWORD_PROMPT.search(prompt_buffer):
                    if password_attempts < args.max_password_retries:
                        os.write(master_fd, password.encode("utf-8") + b"\r")
                        password_attempts += 1
                        prompt_buffer = b""
                    elif password_attempts == args.max_password_retries:
                        write_status(
                            b"\r\n[HPC] Password prompt limit reached. "
                            b"Type the portal password manually if prompted again.\r\n",
                        )
                        password_attempts += 1
                        prompt_buffer = b""
            if stdin_fd in readable:
                user_input = os.read(stdin_fd, 1024)
                if not user_input:
                    break
                if verification_seen and b"\r" in user_input:
                    otp_submitted_ms = int(time.time() * 1000)
                    append_timing_event("otp_submitted")
                    write_status(b"\r\n[HPC] Verifying OTP...\r\n")
                    verification_seen = False
                    last_wait_notice = time.monotonic()
                os.write(master_fd, user_input)
            elif otp_submitted_ms is not None and not otp_feedback_sent:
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
