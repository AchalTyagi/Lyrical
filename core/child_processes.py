"""Track helper windows launched by the main application."""

import os
import subprocess
import sys

from core.logging_config import get_logger

logger = get_logger(__name__)

_processes = []


def _hidden_process_options():
    """Return Windows options that prevent helper consoles from flashing."""
    if os.name != "nt":
        return {}

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "creationflags": subprocess.CREATE_NO_WINDOW,
        "startupinfo": startupinfo,
    }


def start_managed_process(component):
    """Start and track a helper process so it can be closed with Lyrical."""
    if component not in ("app", "settings", "logs"):
        raise ValueError(f"Unknown Lyrical component: {component!r}")

    if getattr(sys, "frozen", False):
        executable = sys.executable
        args = [executable, component]
        cwd = os.path.dirname(executable)
    else:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        args = [sys.executable, os.path.join(project_root, "run.py"), component]
        cwd = project_root

    process = subprocess.Popen(
        args,
        cwd=cwd,
        **_hidden_process_options(),
    )
    _processes.append(process)
    return process


def close_managed_processes():
    """Close tracked process trees when the owning application exits."""
    while _processes:
        process = _processes.pop()
        if process.poll() is not None:
            continue

        failed = False
        try:
            result = subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=5,
                **_hidden_process_options(),
            )
        except (OSError, subprocess.SubprocessError):
            logger.exception("Could not close helper process tree %s", process.pid)
            failed = True
        else:
            if result.returncode:
                logger.warning(
                    "Could not close helper process tree %s: %s",
                    process.pid,
                    result.stderr.strip() or result.stdout.strip(),
                )
                failed = True

        if failed:
            try:
                process.terminate()
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            except OSError:
                logger.exception("Could not terminate helper process %s", process.pid)
