"""python -m mono service install | remove | status

Lets the computer start the app by itself, as a service of the user (systemd). No administrator rights are needed,
except once for starting before anybody signs in, which the command then names.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "mono-no-aware.service"


def unit_path():
    return Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user" / NAME


def unit(folder, python=sys.executable):
    """The service file. It starts in the folder the app is started from now, so .env and the data are found the same way."""
    quote = lambda text: '"' + str(text).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'
    return f"""[Unit]
Description=mono no aware, personal records
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
WorkingDirectory={str(folder).replace("%", "%%")}
ExecStart={quote(python)} -m mono
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


def _run(*words):
    return subprocess.run(["systemctl", "--user", *words], capture_output=True, text=True, timeout=30)


def state():
    """{can, installed, running, on: starts with the computer, here: this very process was started by it}"""
    can = shutil.which("systemctl") is not None
    if not can or not unit_path().is_file():
        return {"can": can, "installed": False, "on": False, "here": False}
    try:
        on = _run("is-enabled", NAME).stdout.strip() == "enabled"
    except (OSError, subprocess.SubprocessError):
        on = False
    return {"can": True, "installed": True, "on": on, "here": bool(os.getenv("INVOCATION_ID")) and NAME in _cgroup()}


def _cgroup():
    try:
        return Path("/proc/self/cgroup").read_text()
    except OSError:
        return ""


def _lingers():
    try:
        return subprocess.run(["loginctl", "show-user", str(os.getuid()), "-p", "Linger", "--value"], capture_output=True, text=True, timeout=10).stdout.strip() == "yes"
    except (OSError, subprocess.SubprocessError):
        return False


def command(words, say=print):
    what = words[0] if words else "status"
    if what not in ("install", "remove", "status"):
        say("Write: python -m mono service install, remove or status")
        return 2
    if not shutil.which("systemctl"):
        say("This computer has no systemd, so the app can't be set up as a service. Docker's restart setting in compose.yaml does the same.")
        return 1
    path = unit_path()
    if what == "install":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(unit(Path.cwd()))
        for words in (("daemon-reload",), ("enable", NAME)):
            done = _run(*words)
            if done.returncode:
                say(done.stderr.strip() or "systemd refused.")
                return 1
        say(f"The app now starts with the computer, from {Path.cwd()}.")
        if not _lingers():
            say(f"To start before you sign in, run once: sudo loginctl enable-linger {os.getenv('USER', '')}")
        say(f"If it is running in a terminal, stop it there first. Then start the service: systemctl --user start {NAME}")
    elif what == "remove":
        _run("disable", "--now", NAME)
        path.unlink(missing_ok=True)
        _run("daemon-reload")
        say("The app no longer starts by itself. Your records are untouched.")
    else:
        now = state()
        say(("Starts with the computer." if now["on"] else "Set up, but switched off." if now["installed"] else "Not set up. Run: python -m mono service install")
            + (f" It is {_run('is-active', NAME).stdout.strip()} now." if now["installed"] else ""))
    return 0
