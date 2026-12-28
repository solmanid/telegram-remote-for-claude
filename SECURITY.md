# Security

Telegram Remote for Claude can run commands on your computer, so security reports matter.

**Please don't open a public issue for a vulnerability.** Use **Security → Report a vulnerability** on this repository. Include the steps to reproduce it and what an attacker could do. Never include your bot token.

Of most interest: ways for someone other than the owner to reach the bot, permission requests that hide or misstate what will run, and leaks of the token or files.

Only the latest version receives fixes.

## If your bot token leaks

1. Send `/revoke` to [@BotFather](https://t.me/BotFather) to get a new token.
2. Put the new token in `.env` on every machine and restart the service.
