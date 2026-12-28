"""Interactive setup: checks the bot token, pairs the owner and writes .env."""
import asyncio
import getpass
import os
import secrets
import socket
import time
from pathlib import Path

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession

import i18n
from cluster import NAME, STALE, Panel, clean_name
from i18n import tr

ENV = Path(__file__).with_name(".env")


async def pair(bot, username: str) -> int:
    """First machine: learn the owner's id from a one-time code."""
    await bot.delete_webhook(drop_pending_updates=True)
    code = secrets.token_hex(4)
    print(tr("\nاز گوشی خودت این کد را به @{0} بفرست:  {1}\nمنتظرم...", username, code))
    owner, offset = None, None
    while owner is None:
        for update in await bot.get_updates(offset=offset, timeout=20):
            offset = update.update_id + 1
            msg = update.message
            if msg and msg.from_user and msg.chat.type == "private" and (msg.text or "").strip() == code:
                owner = msg.from_user.id
    await bot.get_updates(offset=offset, timeout=0)
    return owner


async def join(bot, name: str) -> int:
    """Another machine is already receiving messages, so don't compete with it."""
    owner = int(input(tr("شناسهٔ مالک (در بات /add را بزن): ")).strip())
    pinned = (await bot.get_chat(owner)).pinned_message
    panel = Panel.parse(pinned.text) if pinned else None
    if panel and time.time() - panel.seen.get(name, 0) < STALE:
        raise SystemExit(tr("سیستمی با نام {0} همین حالا آنلاین است. دوباره اجرا کن و نام دیگری بگذار.", name))
    return owner


async def main():
    i18n.use("fa" if input("Language / زبان  [1] English  [2] فارسی : ").strip() == "2" else "en")
    if ENV.exists() and input(tr("فایل .env وجود دارد. بازنویسی شود؟ [y/N] ")).lower() != "y":
        return
    default = clean_name(socket.gethostname())
    name = input(tr("نام این سیستم، مثل laptop یا server [{0}]: ", default)).strip() or default
    if not NAME.fullmatch(name):
        raise SystemExit(tr("نام فقط حروف انگلیسی، عدد، - و _ باشد (حداکثر ۲۰ نویسه)."))
    joining = input(tr("بات روی سیستم دیگری فعال است؟ [y/N] ")).strip().lower() == "y"
    token = getpass.getpass(tr("توکن BotFather (هنگام تایپ دیده نمی‌شود): ")).strip()
    proxy = input(tr("پروکسی تلگرام، مثل socks5://127.0.0.1:1080 (معمولاً خالی): ")).strip()
    claude_proxy = input(tr("پروکسی HTTP کلاد، مثل http://127.0.0.1:8080 (معمولاً خالی): ")).strip()
    health = input(tr("لینک healthchecks.io (اختیاری): ")).strip()

    bot = Bot(token, session=AiohttpSession(proxy=proxy) if proxy else None)
    try:
        me = await bot.get_me()
        owner = await join(bot, name) if joining else await pair(bot, me.username or "")
        await bot.send_message(owner, tr("✅ اتصال تأیید شد. نصب {0} ادامه دارد.", name))
    finally:
        await bot.session.close()

    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(
            f"TELEGRAM_BOT_TOKEN={token}\nOWNER_ID={owner}\nMACHINE_NAME={name}\nBOT_LANGUAGE={i18n.lang}\n"
            f"ROOT_DIR=~\nTELEGRAM_PROXY={proxy}\nCLAUDE_HTTP_PROXY={claude_proxy}\n"
            f"HEALTHCHECK_URL={health}\nCLAUDE_CLI=\n"
        )
    ENV.chmod(0o600)
    print(tr("✅ تنظیمات در .env ذخیره شد."))


if __name__ == "__main__":
    asyncio.run(main())
