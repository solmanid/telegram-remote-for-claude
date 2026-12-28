"""Drives the real dispatcher with fake updates and a fake Telegram transport."""
import asyncio
import os
import tempfile
import time
from datetime import datetime, timezone

os.environ["CLAUDE_TG_DATA"] = tempfile.mkdtemp()

import dotenv  # noqa: E402

_root = os.path.realpath(tempfile.mkdtemp())
dotenv.dotenv_values = lambda *a, **k: {"OWNER_ID": "1", "ROOT_DIR": _root}

import pytest  # noqa: E402
from aiogram import Bot  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.exceptions import TelegramNetworkError  # noqa: E402
from aiogram.types import CallbackQuery, Chat as TgChat, Message, Update, User  # noqa: E402
from claude_agent_sdk import (  # noqa: E402
    AssistantMessage, PermissionResultAllow, PermissionResultDeny, ResultMessage,
    SystemMessage, TextBlock, ToolPermissionContext,
)
from claude_agent_sdk.types import PermissionRuleValue, PermissionUpdate  # noqa: E402

import bot as app  # noqa: E402


class Transport(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls, self.fail = [], 0

    async def make_request(self, bot, method, timeout=None):
        if self.fail:
            self.fail -= 1
            raise TelegramNetworkError(method=method, message="down")
        self.calls.append(method)
        if type(method).__name__ in ("SendMessage", "SendDocument", "SendVoice"):
            return Message(message_id=len(self.calls), date=datetime.now(timezone.utc),
                           chat=TgChat(id=1, type="private"))
        return True

    async def close(self): ...
    async def stream_content(self, *a, **k): yield b""

    def texts(self):
        return [m.text for m in self.calls if type(m).__name__ == "SendMessage"]

    def button(self, label):
        for m in reversed(self.calls):
            for row in getattr(getattr(m, "reply_markup", None), "inline_keyboard", []):
                for b in row:
                    if label in b.text:
                        return b.callback_data
        raise AssertionError(f"no button {label}")


class FakeClaude:
    seen, script = [], None

    def __init__(self, options):
        self.options = options
        self.stopped = asyncio.Event()

    async def __aenter__(self): return self
    async def __aexit__(self, *a): ...
    async def interrupt(self): self.stopped.set()
    async def query(self, prompt): FakeClaude.seen.append((prompt, self.options))

    async def receive_response(self):
        yield SystemMessage("init", {"session_id": "sess-1"})
        if FakeClaude.script:
            await FakeClaude.script(self)
        yield AssistantMessage([TextBlock("جواب **کلاد**")], "m")
        yield ResultMessage("success", 1, 1, False, 1, "sess-1")


@pytest.fixture(autouse=True)
def tg(monkeypatch):
    t = Transport()
    monkeypatch.setattr(app, "bot", Bot("1:a", session=t))
    monkeypatch.setattr(app, "ClaudeSDKClient", FakeClaude)
    FakeClaude.seen, FakeClaude.script = [], None
    app.i18n.use("fa")
    app.saved.clear(); app.chats.clear()
    app.current = app.Chat(_root)
    app.chats.append(app.current)
    return t


def user(uid): return User(id=uid, is_bot=False, first_name="x")


async def say(text, uid=1, age=0, chat_type="private"):
    m = Message(message_id=1, date=datetime.fromtimestamp(time.time() - age, timezone.utc),
                chat=TgChat(id=uid, type=chat_type), from_user=user(uid), text=text)
    await app.dp.feed_update(app.bot, Update(update_id=1, message=m))


async def tap(data, uid=1):
    m = Message(message_id=5, date=datetime.now(timezone.utc), chat=TgChat(id=1, type="private"))
    q = CallbackQuery(id="1", from_user=user(uid), chat_instance="c", data=data, message=m)
    await app.dp.feed_update(app.bot, Update(update_id=1, callback_query=q))


async def until(check):
    for _ in range(300):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


async def test_strangers_and_groups_are_ignored(tg):
    await say("rm -rf", uid=2)
    await say("hi", uid=1, chat_type="group")
    await tap("m:opus", uid=2)
    assert not tg.calls and not FakeClaude.seen and "model" not in app.saved


async def test_prompt_runs_and_session_continues(tg):
    await say("سلام")
    await app.current.task
    assert any("<b>کلاد</b>" in t for t in tg.texts())
    await say("/compact")
    await app.current.task
    assert [(p, o.resume) for p, o in FakeClaude.seen] == [("سلام", None), ("/compact", "sess-1")]
    await say("/new")
    assert app.current.session is None


async def test_folder_browsing(tg):
    os.makedirs(os.path.join(_root, "proj", "sub"), exist_ok=True)
    await say("/cd")
    await tap(tg.button("proj"))
    await tap(tg.button("اجرای کلاد"))
    assert app.current.cwd == os.path.join(_root, "proj")
    await say("/cd ../../..")
    assert "خارج از مسیر" in tg.texts()[-1]
    await say("کار کن")
    await app.current.task
    assert FakeClaude.seen[0][1].cwd == os.path.join(_root, "proj")


@pytest.mark.parametrize("label,kind", [("✅ اجازه", PermissionResultAllow), ("❌ رد", PermissionResultDeny),
                                        ("همیشه", PermissionResultAllow)])
async def test_permission_buttons(tg, label, kind):
    got = []
    ctx = ToolPermissionContext(suggestions=[PermissionUpdate(
        "addRules", rules=[PermissionRuleValue("Bash", "ls *")], behavior="allow", destination="session")])

    async def script(c):
        got.append(await c.options.can_use_tool("Bash", {"command": "ls <x>"}, ctx))
    FakeClaude.script = script
    await say("go")
    await until(lambda: app.buttons)
    await until(lambda: any("ls &lt;x&gt;" in t for t in tg.texts()) and len(tg.texts()) > 2)
    assert not got
    await tap(tg.button(label))
    await app.current.task
    assert isinstance(got[0], kind)
    if label == "همیشه":
        assert got[0].updated_permissions[0].destination == "localSettings"
    elif kind is PermissionResultAllow:
        assert got[0].updated_permissions is None


async def test_question_by_button_and_text(tg):
    got = []
    q = lambda t: {"question": t, "header": "h", "multiSelect": False,  # noqa: E731
                   "options": [{"label": "A", "description": ""}, {"label": "B", "description": ""}]}

    async def script(c):
        got.append(await c.options.can_use_tool("AskUserQuestion", {"questions": [q("q1"), q("q2")]},
                                                ToolPermissionContext()))
    FakeClaude.script = script
    await say("go")
    await until(lambda: any("q1" in t for t in tg.texts()))
    await tap(tg.button("B"))
    await until(lambda: any("q2" in t for t in tg.texts()))
    await say("جواب خودم")
    await app.current.task
    assert got[0].updated_input["answers"] == {"q1": "B", "q2": "جواب خودم"}


async def test_stop_and_queue(tg):
    async def script(c):
        await c.stopped.wait()
    FakeClaude.script = script
    await say("one")
    await until(lambda: app.current.client)
    await say("two")
    assert app.current.queue == ["two"]
    await say("/stop")
    assert not app.current.busy and [p for p, _ in FakeClaude.seen] == ["one"]
    assert any("متوقف شد" in t for t in tg.texts())


async def test_two_projects_run_at_once(tg):
    gate = asyncio.Event()

    async def script(c):
        await gate.wait()
    FakeClaude.script = script
    await say("one")
    first = app.current
    await until(lambda: first.client)
    app.select(_root)
    await say("two")
    second = app.current
    await until(lambda: second.client)
    assert first is not second and first.busy and second.busy
    gate.set()
    await asyncio.gather(first.task, second.task)


async def test_old_prompt_needs_confirmation(tg):
    await say("deploy", age=3600)
    assert not FakeClaude.seen
    await tap(tg.button("اجرا"))
    await app.current.task
    assert FakeClaude.seen[0][0] == "deploy"


async def test_output_survives_outage(tg, monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(app.asyncio, "sleep", lambda s: real(0))
    tg.fail = 3
    await app.send("مهم")
    assert "مهم" in tg.texts()[-1]


async def test_monitor(tg):
    m = app.Monitor()
    t = m.last
    await m.step(t + 30, False, False)
    assert not tg.calls
    await m.step(t + 330, True, True)
    assert "5 دقیقه" in tg.texts()[-1]
    await m.step(t + 360, True, False)
    assert len(tg.texts()) == 1
    await m.step(t + 390, True, False)
    assert "VPN" in tg.texts()[-1]
    await m.step(t + 420, True, True, (True, 90))
    await m.step(t + 450, True, True, (False, 15))
    assert "از برق جدا" in tg.texts()[-2] and "کم است" in tg.texts()[-1]
    await m.step(t + 4050, True, True, (False, 15))
    assert "در خواب" in tg.texts()[-1]


async def test_accounts_are_isolated(tg, tmp_path, monkeypatch):
    monkeypatch.setattr(app.accounts, "BASE", tmp_path)
    monkeypatch.setattr(app, "CLAUDE_CLI", "/bin/false")
    (tmp_path / "work").mkdir()
    await say("سلام")
    await app.current.task
    await say("/account")
    await tap(tg.button("work"))
    assert (app.current.account, app.current.session) == ("work", None)
    await say("سلام")
    await app.current.task
    first, second = (o for _, o in FakeClaude.seen)
    assert "CLAUDE_CONFIG_DIR" not in first.env
    assert second.env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "work") and second.resume is None
    before = os.environ.get("CLAUDE_CONFIG_DIR")
    with app.accounts.using("work"):
        assert os.environ["CLAUDE_CONFIG_DIR"] == str(tmp_path / "work")
    assert os.environ.get("CLAUDE_CONFIG_DIR") == before


async def test_prompt_for_dead_machine_is_not_run_here(tg, monkeypatch):
    class C:
        taken_over_at, seen, active, shared = time.time(), {}, True, app.Shared()
    monkeypatch.setattr(app, "cluster", C)
    await say("deploy", age=30)
    assert not FakeClaude.seen and "اجرا شود" in tg.texts()[-1]


async def test_machines_menu(tg, monkeypatch):
    class C:
        taken_over_at, seen, active, shared = 0, {"kali": 1, "mac": 1}, True, app.Shared(1, "kali")
        live = staticmethod(lambda: ["kali"])
    monkeypatch.setattr(app, "cluster", C)
    await say("/machines")
    assert tg.button("✅ kali") == "sw:kali" and tg.button("🔴 mac") == "sw:mac"


async def test_menu_shows_active_chat_and_navigates_in_place(tg, monkeypatch):
    monkeypatch.setattr(app, "session_title", lambda c: f"title-{c.session}")
    app.select(_root, "11111111-1111-1111-1111-111111111111")
    await say("🏠 منو")
    text = tg.texts()[-1]
    assert "title-1111" in text and _root in text and app.MACHINE in text
    sent = len(tg.texts())
    await tap(tg.button("🧠 مدل"))
    await tap(tg.button("Opus"))
    assert app.saved["model"] == "opus" and tg.button("✅ Opus")
    await tap(tg.button("🏠 منو"))
    assert len(tg.texts()) == sent  # screens replaced each other
    assert "Opus" in tg.calls[-1].text and not FakeClaude.seen


async def test_every_screen_opens(tg, monkeypatch):
    monkeypatch.setattr(app, "CLAUDE_CLI", "/bin/false")

    class C:
        taken_over_at, seen, active, shared = 0, {"kali": 1}, True, app.Shared(1, "kali")
        live = staticmethod(lambda: ["kali"])
        update = None
    monkeypatch.setattr(app, "cluster", C)
    for name in ("menu", "help", "sessions", "all", "projects", "machines", "account", "model", "mode",
                 "slash", "voice", "language", "cd", "new", "history", "export", "stop"):
        before = len(tg.calls)
        await tap(f"n:{name}")
        assert len(tg.calls) > before + 1, name
    for command in app.COMMANDS:
        if command != "channel":
            before = len(tg.texts())
            await say(f"/{command}")
            assert len(tg.texts()) > before, command
    for m in tg.calls:
        for row in getattr(getattr(m, "reply_markup", None), "inline_keyboard", []):
            assert all(len(b.callback_data.encode()) <= 64 for b in row)
    assert not FakeClaude.seen


async def test_result_buttons_stay_with_their_chat(tg, monkeypatch):
    from types import SimpleNamespace
    info = SimpleNamespace(cwd=_root, summary="t")
    monkeypatch.setattr(app, "find_session", lambda s: ("default", info))
    await say("سلام")
    await app.current.task
    button = tg.button("ادامه بده")
    await say("/new")
    await tap(button)
    await app.current.task
    assert [(p, o.resume) for p, o in FakeClaude.seen] == [("سلام", None), ("ادامه بده", "sess-1")]


async def test_stop_button_and_progress_cleanup(tg):
    async def script(c):
        app.current.tools.append("🔧 Bash")
        await c.stopped.wait()
    FakeClaude.script = script
    await say("کار طولانی")
    chat = app.current
    await until(lambda: chat.progress_id)
    stop = tg.button("⏹ توقف")
    await tap(stop)
    assert not chat.busy and chat.progress_id is None
    assert any("کارهای انجام‌شده" in (getattr(m, "text", None) or "") for m in tg.calls)
    count = len(tg.texts())
    await tap(stop)
    assert len(tg.texts()) == count  # an old stop button is harmless


async def test_retry_after_failure(tg, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(app, "find_session", lambda s: ("default", SimpleNamespace(cwd=_root)))

    async def script(c):
        raise RuntimeError("boom")
    FakeClaude.script = script
    await say("درست کن")
    await app.current.task
    FakeClaude.script = None
    await tap(tg.button("تلاش دوباره"))
    await app.current.task
    assert [p for p, _ in FakeClaude.seen] == ["درست کن", "درست کن"]


async def test_claude_command_needs_confirmation(tg):
    app.saved["slash"] = ["compact", "model", "postman:api-testing"]
    await say("/claude")
    with pytest.raises(AssertionError):
        tg.button("/model")
    await tap(tg.button("/postman:api-testing"))
    assert not FakeClaude.seen
    await tap(tg.button("▶️ اجرا"))
    await app.current.task
    assert FakeClaude.seen[0][0] == "/postman:api-testing"


async def test_quick_key_is_not_taken_as_an_answer(tg):
    app.current.waiter = asyncio.get_running_loop().create_future()
    await say("🏠 منو")
    assert not app.current.waiter.done()


async def test_voice_runs_only_after_confirmation(tg, monkeypatch):
    from aiogram.types import Voice

    async def fake(path): return "تست‌ها را اجرا کن"
    monkeypatch.setattr(app, "transcribe", fake)
    monkeypatch.setattr(app.importlib.util, "find_spec", lambda n: True)

    async def download(item, destination): destination.write_bytes(b"x")
    monkeypatch.setattr(type(app.bot), "download", lambda self, item, destination: download(item, destination))

    async def speak():
        m = Message(message_id=1, date=datetime.now(timezone.utc), chat=TgChat(id=1, type="private"),
                    from_user=user(1), voice=Voice(file_id="f", file_unique_id="u", duration=3))
        await app.dp.feed_update(app.bot, Update(update_id=1, message=m))
    await speak()
    assert "تست‌ها را اجرا کن" in tg.texts()[-1] and not FakeClaude.seen
    assert not list((app.DATA / "uploads").glob("voice-*"))
    await tap(tg.button("▶️ اجرا"))
    await app.current.task
    assert [app.SPOKEN_REQUEST.sub("", p) for p, _ in FakeClaude.seen] == ["تست‌ها را اجرا کن"]
    await speak()
    await tap(tg.button("لغو"))
    assert len(FakeClaude.seen) == 1
    await speak()  # a spoken answer to an open question
    app.current.waiter = asyncio.get_running_loop().create_future()
    await tap(tg.button("▶️ اجرا"))
    assert app.current.waiter.result() == "text:تست‌ها را اجرا کن" and len(FakeClaude.seen) == 1


def test_speakable_drops_code_and_markup():
    text = app.speakable("**سلام** `x`\n```py\nprint(1)\n```\n| a | b |\n[لینک](http://a.b) ✅ https://x.y")
    assert text == "سلام x لینک"
    assert len(app.speakable("جمله است. " * 200)) < app.SPOKEN_MAX + 40


async def test_spoken_answer_only_for_voice_prompts(tg, monkeypatch):
    said = []

    async def fake(text): said.append(text)
    monkeypatch.setattr(app, "say_aloud", fake)
    monkeypatch.setattr(app, "speech_ready", lambda: True)

    async def answer(self):
        yield AssistantMessage([TextBlock("متن کامل\n<spoken>خلاصه.</spoken>")], "m")
        yield ResultMessage("success", 1, 1, False, 1, "sess-1")
    monkeypatch.setattr(FakeClaude, "receive_response", answer)

    async def ask(prompt):
        await app.submit(prompt)
        await app.current.task
        await asyncio.sleep(0)
    await ask("متنی")
    assert not said and FakeClaude.seen[-1][0] == "متنی"
    await ask(app.Spoken("صوتی"))
    assert said == ["خلاصه."] and FakeClaude.seen[-1][0].startswith("صوتی\n\n<spoken-request>")
    systems = [o.system_prompt for _, o in FakeClaude.seen]
    assert systems[0] == systems[1]  # the request must travel with the message
    assert not any("spoken" in t or "خلاصه." in t for t in tg.texts())
    await tap("w:always")
    await ask("متنی")
    assert len(said) == 2
    await tap("w:off")
    await ask(app.Spoken("صوتی"))
    assert len(said) == 2


async def test_unanswered_question_is_reminded_then_cleaned_up(tg, monkeypatch):
    monkeypatch.setattr(app, "REMIND_AFTER", (0.02, 0.05))

    def reminders(): return [t for t in tg.texts() if "منتظر جواب توست" in t]

    async def script(c):
        await c.options.can_use_tool("Bash", {"command": "ls"}, ToolPermissionContext())
    FakeClaude.script = script
    await say("go")
    await until(lambda: len(reminders()) == 2)
    await asyncio.sleep(0.1)
    assert len(reminders()) == 2 and app.current.busy
    await tap(tg.button("✅ اجازه"))
    await app.current.task
    await asyncio.sleep(0.02)
    assert sum(type(m).__name__ == "DeleteMessage" for m in tg.calls) >= 2
    await tap("wr")
    await say("go")
    await until(lambda: app.buttons)
    await asyncio.sleep(0.1)
    assert len(reminders()) == 2
    await tap(tg.button("❌ رد"))
    await app.current.task


def test_spoken_request_is_hidden_from_history_and_titles(monkeypatch):
    from types import SimpleNamespace
    sent = f"سلام\n\n{app.SPOKEN_PROMPT}"
    monkeypatch.setattr(app, "get_session_messages", lambda *a, **k: [
        SimpleNamespace(type="user", message={"content": sent}),
        SimpleNamespace(type="assistant", message={"content": [{"type": "text", "text": "جواب\n<spoken>خ</spoken>"}]})])
    assert app.entries("s", "/", "default") == [("👤 تو", "سلام"), ("🤖 کلاد", "جواب")]
    assert app.clean_title(sent) == app.clean_title(sent[:20]) == "سلام"
    assert app.clean_title(None) == "بدون عنوان"


async def test_switching_to_english_and_back(tg):
    await say("/language")
    await tap(tg.button("English"))
    assert app.saved["lang"] == "en"
    keys = [m.reply_markup for m in tg.calls if type(getattr(m, "reply_markup", None)).__name__ == "ReplyKeyboardMarkup"]
    assert keys[-1].keyboard[0][0].text == "🏠 Menu"
    commands = [m for m in tg.calls if type(m).__name__ == "SetMyCommands"][-1].commands
    assert not any(app.RTL_CHARS.search(c.description) for c in commands)
    await say("🏠 منو")  # a tap on the keyboard of the previous language still works
    assert "Active chat" in tg.texts()[-1]
    await say("🏠 Menu")
    assert not FakeClaude.seen
    await say("hi")
    await app.current.task
    assert any("Done" in t for t in tg.texts()) and tg.button("▶️ Continue")
    await say("/language")
    await tap(tg.button("فارسی"))
    assert "چت فعال" in tg.texts()[-1]


async def test_english_interface_shows_no_persian(tg, monkeypatch):
    monkeypatch.setattr(app, "CLAUDE_CLI", "/bin/false")

    class C:
        taken_over_at, seen, active, shared = 0, {"kali": 1, "mac": 1}, True, app.Shared(1, "kali")
        live = staticmethod(lambda: ["kali"])

        @staticmethod
        async def update(**k): ...
    monkeypatch.setattr(app, "cluster", C)
    app.i18n.use("en")
    start = len(tg.calls)
    for command in app.COMMANDS:
        await say(f"/{command}")
    await say("go")
    await app.current.task if app.current.task else None
    m = app.Monitor()
    await m.step(m.last + 5000, True, False, (True, 90))
    await m.step(m.last + 30, True, False, (False, 9))
    for call in tg.calls[start:]:
        text = getattr(call, "text", None) or ""
        text = text.replace("جواب <b>کلاد</b>", "")  # the fake Claude answers in Persian
        for row in getattr(getattr(call, "reply_markup", None), "inline_keyboard", []):
            text += " ".join(b.text for b in row).replace("زبان / Language", "").replace("🇮🇷 فارسی", "")
        assert not app.RTL_CHARS.search(text), text


def test_every_text_is_translated():
    import ast
    import re
    from pathlib import Path
    persian = re.compile("[\u0600-\u06ff]")
    ignored = {".؟!?", "🌐 زبان / Language", "Language / زبان  [1] English  [2] فارسی : "}
    for name in ("bot.py", "cluster.py", "accounts.py", "setup.py"):
        tree = ast.parse(Path(app.__file__).with_name(name).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                assert not any(isinstance(v, ast.Constant) and persian.search(v.value) for v in node.values), \
                    f"{name}:{node.lineno}: use tr() with {{0}} instead of an f-string"
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and persian.search(node.value):
                assert node.value in app.i18n.EN or node.value in ignored, f"{name}:{node.lineno}: {node.value}"
    for fa, en in app.i18n.EN.items():
        assert not persian.search(en) and sorted(re.findall(r"{\d}", fa)) == sorted(re.findall(r"{\d}", en))
