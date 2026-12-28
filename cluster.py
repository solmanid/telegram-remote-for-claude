"""Share one bot token between several computers without a server.

Telegram lets only one process at a time receive a bot's updates, but any number
can send. The machines take turns: a pinned message in the owner's private chat
holds who is active and when each machine was last seen. Only the active machine
calls getUpdates; the others watch the pinned message and wait.
"""
import asyncio
import hashlib
import logging
import re
import time
from dataclasses import dataclass, field, replace

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramConflictError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import i18n
from i18n import tr

log = logging.getLogger("claude-tg.cluster")

NAME = re.compile(r"[A-Za-z0-9_-]{1,20}")
STATE = re.compile(r"state:(\d+)\|([\w-]+)\|(-?\d+)\|([\w=,-]*)(?:\|(\w+))?", re.ASCII)
BEAT = 60  # seconds between heartbeats
STALE = 180  # a machine unseen for this long is offline
FORGET = 30 * 86400


def clean_name(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", raw.split(".")[0]).strip("-")[:20] or "machine"


def rtl_mark() -> str:
    return "\u200f" if i18n.lang == "fa" else ""


def tag(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:4]


@dataclass(order=True)
class Shared:
    """Highest epoch wins, so a lost write is always repaired by the next sync."""

    epoch: int = 0
    active: str = ""
    alert_chat: int = 0
    lang: str = ""


@dataclass
class Panel:
    shared: Shared
    seen: dict[str, int] = field(default_factory=dict)

    @classmethod
    def parse(cls, text: str) -> "Panel | None":
        m = STATE.search(text or "")
        if not m:
            return None
        seen = {}
        for item in filter(None, m[4].split(",")):
            name, _, value = item.partition("=")
            if value.isdigit():
                seen[name] = int(value)
        return cls(Shared(int(m[1]), m[2], int(m[3]), m[5] or ""), seen)

    def render(self, now: float) -> tuple[str, InlineKeyboardMarkup]:
        lines, row = [rtl_mark() + tr("🖥 <b>سیستم‌ها</b>")], []
        for name in sorted(self.seen):
            live = now - self.seen[name] < STALE
            mark = "✅" if name == self.shared.active else "🟢" if live else "🔴"
            note = tr(" (فعال)") if name == self.shared.active else "" if live else tr(" (آفلاین)")
            lines.append(f"{rtl_mark()}{mark} <code>{name}</code>{note}")
            row.append(InlineKeyboardButton(text=f"{mark} {name}", callback_data=f"sw:{name}"))
        beats = ",".join(f"{n}={int(t)}" for n, t in sorted(self.seen.items()))
        s = self.shared
        lines.append(f"\n<code>state:{s.epoch}|{s.active}|{s.alert_chat}|{beats}{'|' + s.lang if s.lang else ''}</code>")
        return "\n".join(lines), InlineKeyboardMarkup(
            inline_keyboard=[row[i : i + 2] for i in range(0, len(row), 2)]
        )


class Cluster:
    def __init__(self, bot, me: str, owner: int, handle, notify, activated,
                 shared: Shared | None = None, clock=time.time, idle: float = 3, poll: int = 10):
        self.bot, self.me, self.owner = bot, me, owner
        self.handle, self.notify, self.activated = handle, notify, activated
        self.shared = shared or Shared()
        self.clock, self.idle, self.poll = clock, idle, poll
        self.seen: dict[str, int] = {}
        self.message_id: int | None = None
        self.written = 0.0
        self.missing_since: float | None = None
        self.taken_over_at = 0.0  # prompts sent before this were meant for another machine
        self.offset: int | None = None
        self.polling = False
        self.online: set[str] | None = None

    # ----- shared state -----

    @property
    def active(self) -> bool:
        return self.shared.active == self.me

    def live(self) -> list[str]:
        now = self.clock()
        return sorted(n for n, t in self.seen.items() if n == self.me or now - t < STALE)

    async def sync(self):
        """Merge the pinned state with ours and refresh our heartbeat when due."""
        now = self.clock()
        pinned = (await self.bot.get_chat(self.owner)).pinned_message
        author = getattr(pinned, "from_user", None)
        panel = Panel.parse(pinned.text) if pinned and author and author.id == self.bot.id else None
        dirty = False
        if panel:
            self.missing_since = None
            self.message_id = pinned.message_id
            if panel.shared > self.shared:
                # A machine running an older version writes no language; keep ours.
                self.shared = replace(panel.shared, lang=panel.shared.lang or self.shared.lang)
                i18n.use(self.shared.lang)
            dirty = panel.shared < self.shared or self.me not in panel.seen
            self.seen = panel.seen
        else:
            self.message_id = None
            self.missing_since = self.missing_since or now
            if not self.shared.active:
                self.shared = Shared(1, self.me)
            # The active machine recreates a lost panel; others only if it never does.
            if not self.active and now - self.missing_since < STALE:
                return
            dirty = True
        if dirty or now - self.written >= BEAT:
            await self.write()

    async def write(self, seen: int | None = None):
        now = self.clock()
        self.seen[self.me] = int(now) if seen is None else seen
        self.seen = {n: t for n, t in self.seen.items() if now - t < FORGET}
        text, markup = Panel(self.shared, self.seen).render(now)
        if self.message_id:
            try:
                await self.bot.edit_message_text(
                    text, chat_id=self.owner, message_id=self.message_id,
                    parse_mode="HTML", reply_markup=markup)
                self.written = now
                return
            except TelegramBadRequest as e:
                if "not modified" in str(e):
                    self.written = now
                    return
                log.warning("panel edit failed, creating a new one: %s", e)
        message = await self.bot.send_message(
            self.owner, text, parse_mode="HTML", reply_markup=markup, disable_notification=True)
        await self.bot.pin_chat_message(self.owner, message.message_id, disable_notification=True)
        self.message_id, self.written = message.message_id, now

    async def update(self, active: str | None = None, alert_chat: int | None = None,
                     lang: str | None = None):
        self.shared = Shared(
            self.shared.epoch + 1,
            self.shared.active if active is None else active,
            self.shared.alert_chat if alert_chat is None else alert_chat,
            self.shared.lang if lang is None else lang,
        )
        try:
            await self.write()
        except TelegramAPIError as e:
            log.warning("state write failed; the next sync repeats it: %s", e)

    # ----- receiving -----

    async def acknowledge(self, offset: int):
        """Tell Telegram that everything before offset is done."""
        while True:
            try:
                await self.bot.get_updates(offset=offset, timeout=0, limit=1)
                return
            except TelegramAPIError as e:
                log.warning("acknowledge failed: %s", e)
                await asyncio.sleep(min(self.idle, 1))

    async def hand_over(self, target: str, offset: int):
        await self.acknowledge(offset)
        self.offset, self.polling = None, False
        await self.update(active=target)

    async def route(self, update) -> bool:
        """Handle machine switching. Returns False once control has moved away."""
        query = update.callback_query
        if not query or query.from_user.id != self.owner:
            return True
        data = query.data or ""
        target, note = None, None
        if data.startswith("sw:"):
            target = data[3:]
            if target == self.me:
                note = tr("{0} همین حالا فعال است.", target)
            elif target not in self.live():
                note = tr("{0} آفلاین است.", target)
            following = update.update_id + 1
        elif data[4:5] == "|" and data[:4] != tag(self.me):
            # The button belongs to another machine: leave the update for it to receive.
            target = next((n for n in self.live() if tag(n) == data[:4]), None)
            note = None if target else tr("سیستمی که این دکمه را ساخته آفلاین است.")
            following = update.update_id
        else:
            return True
        if note or data.startswith("sw:"):
            try:
                await query.answer(note or tr("انتقال به {0}...", target), show_alert=bool(note))
            except TelegramAPIError as e:
                log.debug("answer failed: %s", e)
        if note:
            self.offset = update.update_id + 1
            return True
        await self.hand_over(target, following)  # type: ignore[arg-type]
        return False

    async def watch_peers(self):
        online = set(self.live())
        if self.online is not None and self.live()[:1] == [self.me]:
            for name in sorted(self.online - online):
                await self.notify(tr("🔴 از سیستم {0} بیش از {1} دقیقه خبری نیست (خاموشی، خواب، یا قطع اینترنت و VPN).", name, STALE // 60))
        self.online = online

    async def step(self):
        await self.sync()
        await self.watch_peers()
        if not self.active:
            self.offset, self.polling = None, False
            live = self.live()
            lost = self.shared.active not in live and (self.message_id or self.active)
            if not (lost and live[:1] == [self.me]):
                await asyncio.sleep(self.idle)
                return
            previous = self.shared.active
            self.taken_over_at = self.clock()
            await self.update(active=self.me)
            await self.notify(tr("🔁 {0} در دسترس نیست؛ کنترل خودکار به {1} منتقل شد.", previous, self.me))
        if not self.polling:
            self.polling = True
            await self.activated()
        updates = await self.bot.get_updates(
            offset=self.offset, timeout=self.poll,
            allowed_updates=["message", "callback_query"], request_timeout=self.poll + 20)
        for update in updates:
            before = self.offset
            if not await self.route(update):
                return
            if self.offset != before:
                continue  # answered by route()
            self.offset = update.update_id + 1
            self.handle(update)

    async def run(self):
        conflicts = 0
        while True:
            try:
                await self.step()
                conflicts = 0
            except TelegramConflictError:
                conflicts += 1
                if conflicts == 20:
                    await self.notify(tr("⚠️ برنامهٔ دیگری با همین توکن پیام می‌گیرد. نام سیستم‌ها باید متفاوت باشد."))
                await asyncio.sleep(self.idle)
            except TelegramAPIError as e:
                log.warning("telegram: %s", e)
                await asyncio.sleep(self.idle)
            except Exception:
                log.exception("cluster step failed")
                await asyncio.sleep(self.idle)

    async def leave(self):
        """On shutdown: finish acknowledged work and let others take over in 30 s."""
        await self.write(seen=int(self.clock()) - STALE + 30)
        if self.polling and self.offset:
            # Telegram may still hold our cancelled long poll for a moment.
            await self.acknowledge(self.offset)
