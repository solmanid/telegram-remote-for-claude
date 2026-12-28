"""Runs install.sh with stand-ins for the system tools, so nothing is installed."""
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "install.sh"


def install(tmp_path, system, uid="1000", systemd=True):
    tools, home = tmp_path / "bin", tmp_path / "my home"
    project = home / "telegram-remote-for-claude"
    (project / ".venv/bin").mkdir(parents=True)
    tools.mkdir()
    scripts = {name: "exit 0" for name in ("uv", "claude", "plutil", "launchctl", "loginctl", "sleep")}
    scripts |= {"uname": f"echo {system}", "id": f'[ "$1" = -un ] && echo sam || echo {uid}',
                "systemctl": "exit 0" if systemd else "exit 1"}
    for name, body in scripts.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    shutil.copy(SCRIPT, project)
    (project / ".env").touch()
    (project / ".venv/bin/python").write_text("#!/bin/sh\nexit 0\n")
    (project / ".venv/bin/python").chmod(0o755)
    result = subprocess.run(["bash", str(project / "install.sh")], capture_output=True, text=True,
                            env={"HOME": str(home), "PATH": f"{tools}:/usr/bin:/bin"})
    return result, home, project


def test_macos_writes_a_launch_agent(tmp_path):
    result, home, project = install(tmp_path, "Darwin")
    assert result.returncode == 0, result.stderr
    plist = plistlib.loads((home / "Library/LaunchAgents/com.claude-tg.bot.plist").read_bytes())
    assert plist["ProgramArguments"] == [str(project / ".venv/bin/python"), str(project / "bot.py")]
    assert plist["KeepAlive"] and plist["RunAtLoad"]


def test_linux_writes_a_user_service(tmp_path):
    result, home, project = install(tmp_path, "Linux")
    assert result.returncode == 0, result.stderr
    unit = (home / ".config/systemd/user/claude-tg.service").read_text()
    assert f'ExecStart="{project}/.venv/bin/python" "{project}/bot.py"' in unit and "Restart=always" in unit


def test_other_unix_gets_a_run_script(tmp_path):
    result, _, project = install(tmp_path, "FreeBSD", systemd=False)
    assert result.returncode == 0, result.stderr
    assert subprocess.run(["sh", "-n", str(project / "run.sh")]).returncode == 0


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_root_is_refused(tmp_path, system):
    result, _, _ = install(tmp_path, system, uid="0")
    assert result.returncode == 1 and "not root" in result.stderr
