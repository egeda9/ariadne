"""`TaskLauncherPort` — long jobs started out of band.

Embedding a full history is measured in hours on CPU, so the request that asks
for it must not wait. A port (rather than a bare `subprocess.Popen` in the
service) means tests get a launcher that records instead of spawning, and a
future queue-backed runner is a swap, not a rewrite.

Three things this deliberately does that the first version didn't:

* **Passes the organization through.** Without it the job died on startup with
  "no organization given" while the caller was told "rebuilding in background".
* **Keeps the output.** It used to go to `DEVNULL`, so that failure was
  invisible. A job you cannot see fail is a job you cannot trust.
* **Refuses to start a second copy.** These jobs saturate every core; running
  three at once is slower than running one.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Sequence


class SubprocessTaskLauncher:
    """Runs a registered command detached from the request that triggered it."""

    def __init__(self, root: Path, commands: dict[str, list[str]] | None = None):
        self._root = Path(root)
        self._commands = commands or {
            # -u so the log is readable while the job is still running.
            "embeddings": [sys.executable, "-u", "-m", "src.interfaces.cli", "embed"],
        }

    # ------------------------------------------------------------- bookkeeping
    def _slug(self, name: str, org_id: str | None) -> str:
        return f"{name}-{org_id or 'default'}"

    def log_path(self, name: str, org_id: str | None = None) -> Path:
        return self._root / f"{self._slug(name, org_id)}.log"

    def _pid_path(self, name: str, org_id: str | None) -> Path:
        return self._root / f".{self._slug(name, org_id)}.pid"

    def _alive(self, pid: int, org_id: str | None) -> bool:
        """Is this pid still the job we think it is? Pids get reused, and a
        stale file must not report a run that finished hours ago."""
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return True  # can't verify (not Linux) — trust the pid file
        cmdline = raw.decode(errors="replace").replace("\0", " ")
        return "src.interfaces.cli" in cmdline and (not org_id or org_id in cmdline)

    def running(self, name: str, org_id: str | None = None) -> bool:
        """Whether this job is in flight — however it was started.

        The pid file only knows about runs *we* launched. People also run
        `embed_backfill.py` in a terminal, and a UI that can't see that will
        happily start a second copy to fight the first for the same cores. So
        fall back to scanning for a matching process.
        """
        try:
            pid = int(self._pid_path(name, org_id).read_text())
            if self._alive(pid, org_id):
                return True
        except (OSError, ValueError):
            pass

        marker = self._commands.get(name, [])
        subcommand = marker[-1] if marker else name
        for entry in Path("/proc").iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cmdline = (entry / "cmdline").read_bytes().decode(errors="replace").replace("\0", " ")
            except OSError:
                continue  # vanished between listing and reading, or not ours
            if "src.interfaces.cli" in cmdline and f" {subcommand}" in cmdline:
                if not org_id or org_id in cmdline:
                    return True
        return False

    # ------------------------------------------------------------------ launch
    def launch(self, name: str, org_id: str | None = None,
               args: Sequence[str] = ()) -> str:
        command = self._commands.get(name)
        if command is None:
            return f"unknown task '{name}'"
        if self.running(name, org_id):
            return "already running"

        command = list(command)
        if org_id:
            command += ["--org", org_id]
        command += list(args)
        try:
            log = self.log_path(name, org_id)
            with open(log, "w", encoding="utf-8") as handle:
                process = subprocess.Popen(
                    command, cwd=str(self._root),
                    stdout=handle, stderr=subprocess.STDOUT,
                    start_new_session=True,  # survives the server being restarted
                )
            self._pid_path(name, org_id).write_text(str(process.pid))
            return "started in background"
        except Exception as exc:  # noqa: BLE001 - reported, never fatal
            return f"not started ({exc})"


class NullTaskLauncher:
    """Does nothing; used when a caller explicitly opts out of background work."""

    def launch(self, name: str, org_id: str | None = None,
               args: Sequence[str] = ()) -> str:
        return "skipped"

    def running(self, name: str, org_id: str | None = None) -> bool:
        return False
