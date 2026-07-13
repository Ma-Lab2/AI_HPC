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
import sys
import termios
import tty

PASSWORD_PROMPT = re.compile(rb"password[^\r\n:]*:\s*$", re.IGNORECASE)
VERIFICATION_PROMPT = re.compile(rb"verification code", re.IGNORECASE)
MAX_PASSWORD_RETRIES = 3


def append_timing_event(event: str, **fields: object) -> None:
    path = os.environ.get("HPC_OTP_TIMING_PATH")
    if not path:
        return
    import json
    import time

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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--control-path", required=True)
    parser.add_argument("--persist", default="24h")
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

    command = [
        "ssh",
        "-o",
        "PreferredAuthentications=keyboard-interactive,password",
        "-o",
        "PubkeyAuthentication=no",
        "-o",
        "ControlMaster=auto",
        "-o",
        f"ControlPersist={args.persist}",
        "-o",
        f"ControlPath={args.control_path}",
        "-o",
        "ServerAliveInterval=60",
        "-o",
        "ServerAliveCountMax=3",
        "-o",
        "TCPKeepAlive=yes",
        "-MNf",
        args.spec,
    ]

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

    try:
        if use_terminal_mode:
            tty.setraw(stdin_fd)
        while True:
            readable, _, _ = select.select([master_fd, stdin_fd], [], [], 0.2)
            if master_fd in readable:
                try:
                    data = os.read(master_fd, 4096)
                except OSError:
                    data = b""
                if not data:
                    break
                os.write(stdout_fd, data)
                prompt_buffer = (prompt_buffer + data)[-4096:]
                if VERIFICATION_PROMPT.search(prompt_buffer):
                    verification_seen = True
                if PASSWORD_PROMPT.search(prompt_buffer):
                    if password_attempts < args.max_password_retries:
                        os.write(master_fd, password.encode("utf-8") + b"\r")
                        password_attempts += 1
                        prompt_buffer = b""
                    elif password_attempts == args.max_password_retries:
                        os.write(
                            stdout_fd,
                            (
                                b"\r\n[HPC] Password prompt limit reached. "
                                b"Type the portal password manually if prompted again.\r\n"
                            ),
                        )
                        password_attempts += 1
                        prompt_buffer = b""
            if stdin_fd in readable:
                user_input = os.read(stdin_fd, 1024)
                if not user_input:
                    break
                if verification_seen and b"\r" in user_input:
                    append_timing_event("otp_submitted")
                    append_timing_event("otp_feedback")
                    os.write(
                        stdout_fd,
                        b"\r\n[HPC] Verifying OTP...\r\n",
                    )
                    verification_seen = False
                os.write(master_fd, user_input)
    finally:
        if use_terminal_mode and original_terminal is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, original_terminal)
        os.close(master_fd)
        password = ""

    _, status = os.waitpid(child_pid, 0)
    return os.waitstatus_to_exitcode(status)


if __name__ == "__main__":
    raise SystemExit(main())
