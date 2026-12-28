"""Several machines sharing one simulated Telegram bot."""
import asyncio
from types import SimpleNamespace as NS

import pytest
from aiogram.exceptions import TelegramConflictError, TelegramNetworkError

import i18n
from cluster import STALE, Cluster, Panel, Shared, clean_name, tag


class Telegram:
    """Update queue with real confirm-by-offset semantics plus one pinned message."""

    def __init__(self):
        self.now, self.queue, self.next, self.pinned = 1_000_000.0, [], 1, None
        self.receiving = 0

    def push(self, data=None, text=None, uid=1):
        async def answer(note, show_alert=False): self.notes.append(note)
        query = NS(data=data, from_user=NS(id=uid), answer=answer) if data else None
        self.queue.append(NS(update_id=self.next, callback_query=query, text=text))
        self.next += 1
    notes: list = []


class FakeBot:
    id = 99

    def __init__(self, tg): self.tg, self.down = tg, False

    def check(self):
        if self.down:
            raise TelegramNetworkError(method=None, message="down")  # type: ignore[arg-type]

    async def get_chat(self, _):
        self.check()
        await asyncio.sleep(0)
        p = self.tg.pinned
        return NS(pinned_message=p and NS(text=p[1], message_id=p[0], from_user=NS(id=99)))

    async def edit_message_text(self, text, message_id, **_):
        self.check()
        await asyncio.sleep(0)
        self.tg.pinned = (message_id, text)

    async def send_message(self, _, text, **k):
        self.check()
        self.sent = text
        return NS(message_id=7)

    async def pin_chat_message(self, _, message_id, **k): self.tg.pinned = (message_id, self.sent)

    async def get_updates(self, offset=None, timeout=0, limit=100, **k):
        self.check()
        assert not self.tg.receiving, "two machines received at once"
        self.tg.receiving += 1
        try:
            if offset:
                self.tg.queue = [u for u in self.tg.queue if u.update_id >= offset]
            await asyncio.sleep(0)
            return self.tg.queue[:limit]
        finally:
            self.tg.receiving -= 1


class Node:
    def __init__(self, tg, name, shared=None):
        self.bot, self.got, self.alerts, self.starts = FakeBot(tg), [], [], 0
        self.c = Cluster(self.bot, name, 1, lambda u: self.got.append(u), self.alert, self.start,
                         shared, clock=lambda: tg.now, idle=0, poll=0)

    async def alert(self, text): self.alerts.append(text)
    async def start(self): self.starts += 1
    def texts(self): return [u.text for u in self.got]


async def spin(*nodes, rounds=6):
    for _ in range(rounds):
        for n in nodes:
            await n.c.step()


@pytest.fixture
async def pair():
    tg = Telegram(); tg.notes = []
    kali, mac = Node(tg, "kali"), Node(tg, "mac")
    await spin(kali, mac)
    assert kali.c.active and not mac.c.active and mac.c.live() == ["kali", "mac"]
    return tg, kali, mac


async def test_switch_moves_later_messages_only(pair):
    tg, kali, mac = pair
    tg.push(text="before"); tg.push(data="sw:mac"); tg.push(text="after")
    await spin(kali, mac)
    assert kali.texts() == ["before"] and mac.texts() == ["after"]
    assert mac.starts == 1 and mac.c.active and not kali.c.active
    tg.push(data="sw:kali"); tg.push(text="again")
    await spin(kali, mac)
    assert kali.texts() == ["before", "again"] and mac.texts() == ["after"]


async def test_button_of_other_machine_is_delivered_there(pair):
    tg, kali, mac = pair
    button = f"{tag('mac')}|b:key:y"
    tg.push(text="x"); tg.push(data=button)
    await spin(kali, mac)
    assert kali.texts() == ["x"]
    assert [u.callback_query.data for u in mac.got] == [button]


async def test_stranger_cannot_switch(pair):
    tg, kali, mac = pair
    tg.push(data="sw:mac", uid=666)
    await spin(kali, mac)
    assert kali.c.active


async def test_dead_machine_is_reported_and_replaced(pair):
    tg, kali, mac = pair
    tg.push(text="for kali")
    tg.now += STALE + 1
    await mac.c.step()
    assert mac.c.active and mac.texts() == ["for kali"]
    assert mac.c.taken_over_at == tg.now  # lets the bot ask before running it here
    assert any("kali بیش از" in a for a in mac.alerts)
    await spin(kali, mac)  # kali wakes up and must not grab control back
    assert mac.c.active and not kali.c.active and kali.got == []


async def test_switch_to_offline_machine_is_refused(pair):
    tg, kali, mac = pair
    for _ in range(4):
        tg.now += 50
        await kali.c.step()
    tg.push(data="sw:mac"); tg.push(text="still here")
    await spin(kali)
    assert kali.c.active and "آفلاین" in tg.notes[-1] and kali.texts() == ["still here"]


async def test_lost_write_heals(pair):
    tg, kali, mac = pair
    old = tg.pinned
    tg.push(data="sw:mac")
    await kali.c.step()
    tg.pinned = old  # a concurrent heartbeat overwrote the switch
    await spin(kali, mac)
    assert mac.c.active and not kali.c.active


async def test_unpinned_panel_is_recreated(pair):
    tg, kali, mac = pair
    tg.pinned = None
    await spin(mac, kali)
    assert kali.c.active and mac.c.live() == ["kali", "mac"]


async def test_leave_hands_control_over_after_grace(pair):
    tg, kali, mac = pair
    await kali.c.leave()
    await mac.c.step()
    assert not mac.c.active
    tg.now += 31
    await mac.c.step()
    assert mac.c.active


async def test_leave_is_recorded_despite_conflict(pair):
    tg, kali, mac = pair
    tg.push(text="done")
    await kali.c.step()
    real, fails = kali.bot.get_updates, [1, 1]

    async def conflicted(**k):
        if fails:
            fails.pop()
            raise TelegramConflictError(method=None, message="Conflict")  # type: ignore[arg-type]
        return await real(**k)
    kali.bot.get_updates = conflicted
    await kali.c.leave()
    assert not tg.queue  # "done" cannot run a second time elsewhere
    tg.now += 31
    await mac.c.step()
    assert mac.c.active and mac.got == []


async def test_language_is_shared_and_survives_older_versions(pair):
    tg, kali, mac = pair
    await kali.c.update(lang="en")
    await mac.c.step()
    assert mac.c.shared.lang == "en" and i18n.lang == "en"
    # An older version hands control over without writing a language.
    epoch = kali.c.shared.epoch + 1
    beats = ",".join(f"{n}={t}" for n, t in kali.c.seen.items())
    tg.pinned = (7, f"state:{epoch}|mac|0|{beats}")
    await spin(kali, mac)
    assert mac.c.active and Panel.parse(tg.pinned[1]).shared.lang == "en"
    i18n.use("fa")


async def test_concurrent_machines_never_receive_together():
    tg = Telegram(); tg.notes = []
    nodes = [Node(tg, n) for n in ("a", "b", "c")]
    await spin(*nodes)
    tasks = [asyncio.create_task(n.c.run()) for n in nodes]
    for i, target in enumerate("bcabca"):
        tg.push(data=f"sw:{target}"); tg.push(text=str(i))
        await asyncio.sleep(0.03)
    for t in tasks:
        t.cancel()
    assert sorted(x for n in nodes for x in n.texts()) == list("012345")


def test_panel_round_trip():
    text, _ = Panel(Shared(3, "kali", -100123), {"kali": 5, "mac-1": 9}).render(10)
    panel = Panel.parse(text)
    assert panel and panel.shared == Shared(3, "kali", -100123) and panel.seen == {"kali": 5, "mac-1": 9}
    assert Panel.parse("random pinned text") is None
    assert clean_name("Sam’s MacBook.local") == "Sam-s-MacBook"
