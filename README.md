**English** · [فارسی](docs/README.fa.md)

# Telegram Remote for Claude

[![CI](https://github.com/solmanid/telegram-remote-for-claude/actions/workflows/ci.yml/badge.svg)](https://github.com/solmanid/telegram-remote-for-claude/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![macOS | Linux](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey.svg)

**Control Claude Code on your own computers from Telegram.** Send a prompt from your phone, approve commands with a button, and switch between projects, machines and accounts. No server, no open ports.

![Three example chats: the menu, approving a command, and a voice prompt](docs/demo.png)

## Features

- **Real sessions.** Start new chats or continue the ones you began in the terminal, in any folder.
- **You approve.** When Claude needs permission, you see the exact command or diff and tap Allow or Deny. Unanswered requests send reminders.
- **Several machines, one bot.** Switch between your laptop and workstation with a tap. If one goes offline, another tells you and takes over.
- **Voice both ways.** Speak a prompt in English or Persian, check the text, run it, and hear a short spoken summary. Speech is processed locally.
- **Made for a phone.** Menus, live progress, a stop button, history, file transfer, and full-chat export.
- **Proper right-to-left text.** Persian prose reads right to left while code stays left to right. The interface is in English and Persian.
- **Several Claude accounts** per machine, with separate logins and history.

## Quick start

You need macOS or Linux, [Claude Code](https://code.claude.com/docs) signed in, and [uv](https://docs.astral.sh/uv/getting-started/installation/).

1. Create a bot with [@BotFather](https://t.me/BotFather) (`/newbot`) and copy its token.
2. Run this as your normal user, not root:

   ```bash
   git clone https://github.com/solmanid/telegram-remote-for-claude.git ~/telegram-remote-for-claude
   cd ~/telegram-remote-for-claude
   ./install.sh
   ```

3. Send the pairing code it prints to your bot. Only your Telegram account is accepted from then on.

The installer adds a launchd service on macOS or a systemd user service on Linux, so the bot starts by itself. It also downloads about 1.8 GB of speech models.

**Add another machine:** repeat the steps with the same token and a different name, and answer `y` when asked whether the bot already runs elsewhere.

## How it works

```mermaid
flowchart LR
    P[Your phone] <--> T[Telegram]
    B[The bot on your computer] -- asks for new messages --> T
    B --> C[Claude Code] --> F[Your files and shell]
    C <--> A[Anthropic API]
```

The bot connects out to Telegram, so nothing connects in to your computer. It runs Claude Code through the official [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview).

Telegram lets only one process receive a bot's messages. With several machines, they take turns using a pinned message in your chat as shared state. Keep that message pinned.

## Security

**This bot is a remote terminal. Read this before installing it.**

- Anyone who controls your Telegram account can run commands on your computer. Turn on two-step verification.
- Bot chats are not end-to-end encrypted. Your prompts, code and output pass through Telegram.
- Anything your Claude Code settings already allow runs without asking.
- Running Claude in a folder loads that project's settings and hooks. Don't open projects you don't trust.
- `ROOT_DIR` limits the folder browser and `/file`, not Claude itself.
- The bot makes outbound connections, so inbound firewall rules don't stop it. On a work computer, ask first.

Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## Commands

| Command | What it does |
|---|---|
| `/menu` | Active chat, status and all buttons |
| `/cd`, `/projects` | Browse folders, recent projects |
| `/new`, `/sessions` | New chat, earlier chats |
| `/history`, `/export` | Read the chat, or get it as a file |
| `/stop`, `/status` | Stop the work, check the connection |
| `/machines`, `/account`, `/add` | Switch machine or account, or add one |
| `/model`, `/mode`, `/voice`, `/language` | Settings |
| `/claude` | Claude's own commands and skills |
| `/file`, `/channel` | Get a file, send alerts to a channel |

Everything else you type goes to Claude, including commands such as `/compact`.

## Configuration

Settings live in `.env`; see [.env.example](.env.example). Restart the service after a change:

```bash
systemctl --user restart claude-tg                        # Linux
launchctl kickstart -k gui/$(id -u)/com.claude-tg.bot     # macOS
```

**Another Claude account:** `.venv/bin/python accounts.py add work`, then `/account` in the bot.

**Voice model:** on a 2013 desktop CPU without a GPU, a 14-second Persian message took about 22 seconds with the default `large-v3-turbo` and 7 seconds with the less accurate `VOICE_MODEL=small`. The default needs about 2 GB of memory while it works.

**Logs:** `journalctl --user -u claude-tg -f` on Linux, `~/Library/Logs/claude-tg.log` on macOS.

## Limitations

- The computer must be on, awake and online. Closing a laptop's lid usually puts it to sleep.
- Claude's process ends after each answer, so background tasks are turned off.
- Terminal-only screens such as `/login` don't work in the bot.
- Don't continue the same chat from the terminal and the bot at the same time.

## Alternatives

Anthropic offers [Remote Control](https://code.claude.com/docs/en/remote-control), which uses the Claude app, and a [Telegram channel plugin](https://code.claude.com/docs/en/channels) for one open session. Try those first if they cover your needs. This project adds several machines and projects in one chat, voice, and Persian support.

## Usage and accounts

Each person runs their own copy with their own Claude Code login, and prompts count toward that account's usage. An idle bot uses none. Check that your use fits [Anthropic's terms](https://www.anthropic.com/legal); don't offer your login to others through a shared bot.

## Contributing

Bug reports, translations and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE). Optional voice support uses [Piper](https://github.com/OHF-Voice/piper1-gpl), which is GPL-3.0.

This is an independent project. It is not affiliated with or endorsed by Anthropic or Telegram.
