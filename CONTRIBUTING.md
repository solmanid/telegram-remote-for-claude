# Contributing

```bash
uv sync --extra voice
uv run pytest
uvx pyright --pythonpath .venv/bin/python *.py
```

The tests use a simulated Telegram and a fake Claude, so they need no token and use no quota. If the bot is installed from the same folder, set `UV_PROJECT_ENVIRONMENT` to another path so you don't change the environment it runs in.

| File | Purpose |
|---|---|
| `bot.py` | Telegram interface and Claude sessions |
| `cluster.py` | Taking turns between machines |
| `voice.py` | Speech recognition and speech |
| `formatting.py` | Markdown to Telegram HTML, right-to-left text |
| `accounts.py`, `setup.py`, `install.sh` | Accounts and installation |
| `i18n.py` | Translations |

**Text:** the Persian text in the code is the lookup key. Wrap it in `tr()` and add the English to `EN` in `i18n.py`; a test fails if one is missing. If you don't write Persian, open the pull request with English and say so.

**Permissions:** a change must never hide or shorten what a person is asked to approve.

Please open an issue before starting on a large change.
