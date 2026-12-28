"""Several Claude logins on one computer, each in its own Claude config folder.

Usage:  accounts.py add NAME | accounts.py list
"""
import json
import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import i18n
from i18n import tr

BASE = Path(os.environ.get("CLAUDE_TG_DATA", "~/.claude-tg")).expanduser() / "accounts"
DEFAULT = "default"
# Preferences and permission rules are shared; logins and conversations are not.
SHARED = ("settings.json", "CLAUDE.md", "skills", "commands", "agents")


def names() -> list[str]:
    extra = sorted(p.name for p in BASE.iterdir() if p.is_dir()) if BASE.is_dir() else []
    return [DEFAULT, *extra]


def env_for(name: str) -> dict[str, str]:
    return {} if name == DEFAULT else {"CLAUDE_CONFIG_DIR": str(BASE / name)}


@contextmanager
def using(name: str):
    """Point the SDK's session readers at an account.

    Changes this process's environment, so never await inside the block.
    """
    old = os.environ.get("CLAUDE_CONFIG_DIR")
    os.environ.update(env_for(name))
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = old


def status(name: str, cli: str, extra_env: dict[str, str] | None = None) -> str:
    try:
        out = subprocess.run([cli, "auth", "status"], capture_output=True, text=True, timeout=20,
                             env={**os.environ, **(extra_env or {}), **env_for(name)}).stdout
        data = json.loads(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return tr("نامشخص")
    if not data.get("loggedIn"):
        return tr("❌ وارد نشده")
    return " · ".join(str(x) for x in (data.get("email"), data.get("subscriptionType")) if x) or tr("✅ واردشده")


def add(name: str, cli: str) -> int:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", name) or name == DEFAULT:
        print(tr("نام فقط حروف انگلیسی، عدد، - و _ (حداکثر ۲۰ نویسه) و غیر از default باشد."))
        return 1
    folder = BASE / name
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    for item in SHARED:
        source, link = Path.home() / ".claude" / item, folder / item
        if source.exists() and not link.exists():
            link.symlink_to(source)
    env = {**os.environ, **env_for(name)}
    code = subprocess.run([cli, "auth", "login"], env=env).returncode
    print(f"{name}: {status(name, cli)}")
    return code


def main(argv: list[str]) -> int:
    from dotenv import dotenv_values

    conf = dotenv_values(Path(__file__).with_name(".env"))
    i18n.use(conf.get("BOT_LANGUAGE"))
    cli = conf.get("CLAUDE_CLI") or shutil.which("claude")
    if not cli:
        print(tr("دستور claude پیدا نشد."))
        return 1
    if proxy := conf.get("CLAUDE_HTTP_PROXY"):
        os.environ.update(HTTPS_PROXY=proxy, HTTP_PROXY=proxy)
    if len(argv) == 2 and argv[0] == "add":
        return add(argv[1], cli)
    if argv == ["list"]:
        for name in names():
            print(f"{name}: {status(name, cli)}")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
