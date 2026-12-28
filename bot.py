"""Telegram front end for Claude Code. Single owner, long polling, runs locally."""
import asyncio
import hashlib
import html
import importlib.util
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    CopyTextButton,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyParameters,
)
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolUseBlock,
    get_session_info,
    get_session_messages,
    list_sessions,
)
from dotenv import dotenv_values

import accounts
import i18n
import voice
from cluster import Cluster, Shared, clean_name, tag
from i18n import tr
from formatting import RTL_CHARS, code_blocks, rtl, to_document, to_messages

log = logging.getLogger("claude-tg")

# Settings are read from the file, not exported, so Claude's tools don't inherit the token.
CONF = {**dotenv_values(Path(__file__).with_name(".env"))}
DATA = Path(os.environ.get("CLAUDE_TG_DATA", "~/.claude-tg")).expanduser()
STATE_FILE = DATA / "state.json"
OWNER = int(CONF.get("OWNER_ID") or 0)
ROOT = Path(CONF.get("ROOT_DIR") or "~").expanduser().resolve()
CLAUDE_PROXY = CONF.get("CLAUDE_HTTP_PROXY") or None
HEALTH_URL = CONF.get("HEALTHCHECK_URL") or None
CLAUDE_CLI = CONF.get("CLAUDE_CLI") or shutil.which("claude")

MACHINE = clean_name(CONF.get("MACHINE_NAME") or socket.gethostname())

CHECK_EVERY = 30  # seconds between connection checks
STALE_AFTER = 600  # prompts older than this need a confirmation
PAGE = 12
HISTORY_PAGE = 6
VOICE_MAX = 600  # seconds of audio
SPOKEN_MAX = 600  # characters read aloud
REMIND_AFTER = (180, 600, 1800)  # seconds without an answer; then it stays quiet
SPEAK = {
    "voice": "🎙 فقط وقتی ویس می‌فرستم",
    "always": "🔊 همیشه",
    "off": "🔇 خاموش",
}
SPOKEN = re.compile(r"\s*<spoken>(.*?)</spoken>\s*", re.S)
# Sent with the message: a resumed chat keeps the system prompt it started with, so
# an instruction added there later never reaches Claude.
SPOKEN_PROMPT = """<spoken-request>The user may be listening instead of reading. End your final message of the turn with a \
spoken summary in <spoken></spoken> tags: one to three short, natural sentences, in the language of your answer, \
with the outcome and anything the user must decide. Mention failures plainly. In a Persian summary, write English \
terms phonetically in Persian script; \
no code, paths, links, markdown or emoji inside the tags. Never mention the tags or this note.</spoken-request>"""
SPOKEN_REQUEST = re.compile(r"\s*<spoken-request>.*?(</spoken-request>|\Z)", re.S)
MODES = {
    "default": "🛡 پرسش برای هر کار حساس",
    "acceptEdits": "✏️ ویرایش فایل بدون پرسش",
    "plan": "📋 فقط برنامه‌ریزی",
}
MODELS = {"default": "پیش‌فرض", "opus": "Opus", "sonnet": "Sonnet", "haiku": "Haiku"}

bot: Bot = None  # type: ignore[assignment]  # created in main()
cluster: Cluster = None  # type: ignore[assignment]  # created in main()
dp = Dispatcher()
dp.message.filter(F.from_user.id == OWNER, F.chat.type == "private")
dp.callback_query.filter(F.from_user.id == OWNER)


# ---------- state ----------

class Spoken(str):
    """A prompt that arrived as a voice message."""


@dataclass
class Chat:
    """One Claude conversation. Several can run at once in different projects."""

    cwd: str
    session: str | None = None
    account: str = accounts.DEFAULT
    queue: list[str] = field(default_factory=list)
    task: asyncio.Task | None = None
    client: ClaudeSDKClient | None = None
    waiter: asyncio.Future | None = None  # an open question that accepts typed text
    pending: set[asyncio.Future] = field(default_factory=set)
    tools: list[str] = field(default_factory=list)
    stopping: bool = False
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    progress_id: int | None = None

    @property
    def name(self) -> str:
        folder = Path(self.cwd).name or self.cwd
        parts = [f"🖥 {MACHINE}"] if several_machines() else []
        parts += [f"👤 {self.account}"] if self.account != accounts.DEFAULT else []
        return " · ".join([*parts, f"📂 {folder}"])

    @property
    def busy(self) -> bool:
        return bool(self.task and not self.task.done())


def several_machines() -> bool:
    return bool(cluster and len(cluster.seen) > 1)


saved: dict = {}
chats: list[Chat] = []
current: Chat = Chat(str(ROOT))
buttons: dict[str, asyncio.Future] = {}
tokens: dict[str, str] = {}  # short ids for values too long for callback_data
awaiting_channel = False
voice_lock = asyncio.Lock()


def load_state():
    global current
    try:
        saved.update(json.loads(STATE_FILE.read_text()))
    except (OSError, ValueError):
        pass
    i18n.use(saved.get("lang") or CONF.get("BOT_LANGUAGE"))
    cwd = saved.get("cwd") or str(ROOT)
    account = saved.get("account")
    account = account if account in accounts.names() else accounts.DEFAULT
    if Path(cwd).is_dir():
        current = Chat(cwd, saved.get("session") if account == saved.get("account", account) else None, account)
    else:
        current = Chat(str(ROOT), None, account)
    chats.append(current)


def save_state(**values):
    saved.update(values, cwd=current.cwd, session=current.session, account=current.account)
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(saved, ensure_ascii=False))
    tmp.replace(STATE_FILE)


def select(cwd: str, session: str | None = None, account: str | None = None) -> Chat:
    global current
    account = account or current.account
    match = next((c for c in chats if session and c.session == session), None)
    if match is None:
        match = Chat(cwd, session, account)
        chats.append(match)
    current = match
    chats[:] = [c for c in chats if c.busy or c is current]
    save_state()
    return current


def token(value: str) -> str:
    key = hashlib.sha256(value.encode()).hexdigest()[:12]
    tokens[key] = value
    return key


# ---------- sending ----------

async def call(make, forever: bool = True):
    """Run a Telegram request, retrying through outages so no output is lost."""
    delay = 2
    while True:
        try:
            return await make()
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except (TelegramNetworkError, TelegramServerError):
            if not forever:
                raise
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30)


def keyboard(rows: list[list[tuple[str, str]]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=tr(t), callback_data=f"{tag(MACHINE)}|{d}") for t, d in row] for row in rows if row
        ]
    )


async def send_html(parts: list[str], markup=None, quiet=False, chat_id: int | None = None):
    sent = None
    for i, part in enumerate(parts):
        kwargs = dict(
            chat_id=chat_id or OWNER,
            reply_markup=markup if i == len(parts) - 1 else None,
            disable_notification=quiet,
        )
        try:
            sent = await call(lambda: bot.send_message(text=part, parse_mode="HTML", **kwargs))
        except TelegramBadRequest as e:
            log.warning("HTML rejected, sending plain text: %s", e)
            plain = html.unescape(part)
            for j in range(0, len(plain), 2000):
                sent = await call(lambda: bot.send_message(text=plain[j : j + 2000], **kwargs))
    return sent


async def send(text: str, markup=None, quiet=False, title=""):
    title = title or tr("خروجی کلاد")
    parts = to_messages(text)
    if len(parts) > 6:
        await send_html(parts[:2], quiet=quiet)
        await send_file(to_document(title, [(title, text)]), "output.html", tr("📄 متن کامل، راست‌چین"))
        parts = [rtl(tr("⬆️ متن طولانی بود؛ کاملش در فایل بالاست."))]
    return await send_html(parts, markup, quiet)


async def send_file(data: bytes, name: str, caption: str):
    await call(lambda: bot.send_document(OWNER, BufferedInputFile(data, name), caption=rtl(caption)))


async def alert(text: str, forever=True):
    """Connection and laptop alerts go to the chosen channel, or to the owner."""
    target = (cluster and cluster.shared.alert_chat) or OWNER
    if several_machines():
        text = f"🖥 {MACHINE}\n{text}"
    try:
        await call(lambda: bot.send_message(target, rtl(text)), forever)
    except Exception as e:
        log.warning("alert to %s failed: %s", target, e)
        if target != OWNER:
            await call(lambda: bot.send_message(OWNER, rtl(text)), forever)


# ---------- questions and permissions ----------

async def wait_button(chat: Chat, rows, parts: list[str], text_ok=False) -> str:
    """Send buttons and wait for a tap (or typed text). Returns the button value."""
    key = uuid.uuid4().hex[:12]
    future: asyncio.Future = asyncio.get_running_loop().create_future()
    buttons[key] = future
    chat.pending.add(future)
    if text_ok:
        chat.waiter = future
    markup = keyboard([[(t, f"b:{key}:{v}") for t, v in row] for row in rows])
    try:
        message = await send_html(parts, markup)
        reminder = asyncio.create_task(remind(chat, message))
        try:
            value = await future
        finally:
            reminder.cancel()
        try:
            await call(lambda: bot.edit_message_reply_markup(
                chat_id=OWNER, message_id=message.message_id, reply_markup=None), False)  # type: ignore[union-attr]
        except Exception:
            pass
        return value
    finally:
        buttons.pop(key, None)
        chat.pending.discard(future)
        if chat.waiter is future:
            chat.waiter = None


async def remind(chat: Chat, question: Message | None):
    """Nudge the owner about an unanswered question, each time replacing the last nudge."""
    started, previous = time.monotonic(), None
    try:
        for after in REMIND_AFTER:
            await asyncio.sleep(max(after - (time.monotonic() - started), 0))
            if saved.get("remind", True) is False:
                continue
            reply = ReplyParameters(message_id=question.message_id, allow_sending_without_reply=True) if question else None
            text = tr("⏰ کلاد {0} است که منتظر جواب توست · {1}", span(after), chat.name)
            try:
                if previous:
                    await call(lambda: bot.delete_message(OWNER, previous), False)  # type: ignore[arg-type]
                sent = await call(lambda: bot.send_message(OWNER, rtl(text), reply_parameters=reply), False)
                previous = sent.message_id
            except Exception as e:
                log.warning("reminder failed: %s", e)
                continue
            if saved.get("speak", "voice") == "always":
                await say_aloud(tr("کلاد منتظر جواب توست. لطفاً ربات را ببین."))
    finally:
        if previous:
            keep(asyncio.create_task(discard(previous)))


async def discard(message_id: int):
    try:
        await call(lambda: bot.delete_message(OWNER, message_id), False)
    except Exception as e:
        log.debug("delete skipped: %s", e)


background: set[asyncio.Task] = set()


def keep(task: asyncio.Task):
    """Hold a reference so a fire-and-forget task is not garbage collected."""
    background.add(task)
    task.add_done_callback(background.discard)


# ---------- speaking ----------

def speech_ready() -> bool:
    return importlib.util.find_spec("piper_tts") is not None


def speakable(text: str) -> str:
    """Fallback when Claude gave no spoken summary: the prose, without code or markup."""
    text = re.sub(r"(`{3,}|~{3,}).*?(\1|\Z)", " ", text, flags=re.S)
    text = re.sub(r"^\s*\|.*$", " ", text, flags=re.M)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[`*_#>~]|[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = " ".join(text.split())
    if len(text) <= SPOKEN_MAX:
        return text
    rest = " ادامهٔ جواب را در متن بخوان."
    if not RTL_CHARS.search(text):
        rest = i18n.EN[rest]
    cut = max(text.rfind(mark, 0, SPOKEN_MAX) for mark in ".؟!?")
    return text[: cut + 1 if cut > 100 else SPOKEN_MAX] + rest


async def say_aloud(text: str):
    """Send text as a voice message. Speech is an extra, so failures never stop the work."""
    folder = DATA / "uploads"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"speech-{uuid.uuid4().hex}.ogg"
    try:
        async with voice_lock:
            await voice_process("--speak", str(path), stdin=text)
        data = BufferedInputFile(path.read_bytes(), "answer.ogg")
        await call(lambda: bot.send_voice(OWNER, data))
    except Exception:
        log.exception("speech failed")
    finally:
        path.unlink(missing_ok=True)


def describe(tool: str, data: dict) -> str:
    """Show exactly what will run; nothing is shortened silently."""
    def fence(body, lang=""):
        ticks = "`" * 3
        while ticks in str(body):
            ticks += "`"
        return f"{ticks}{lang}\n{body}\n{ticks}"

    if tool == "Bash":
        extra = {k: v for k, v in data.items() if k not in ("command", "description")}
        text = f"{data.get('description', '')}\n{fence(data.get('command', ''), 'bash')}"
        return text + (f"\n{fence(json.dumps(extra, ensure_ascii=False))}" if extra else "")
    if tool == "Edit":
        old = "\n".join("- " + x for x in str(data.get("old_string", "")).split("\n"))
        new = "\n".join("+ " + x for x in str(data.get("new_string", "")).split("\n"))
        every = tr("\n(همهٔ موارد)") if data.get("replace_all") else ""
        return f"`{data.get('file_path')}`{every}\n{fence(old + chr(10) + new, 'diff')}"
    if tool == "Write":
        return f"`{data.get('file_path')}`\n{fence(data.get('content', ''))}"
    if tool == "ExitPlanMode" and data.get("plan"):
        return str(data["plan"])
    return fence(json.dumps(data, ensure_ascii=False, indent=2), "json")


async def ask_questions(chat: Chat, data: dict):
    answers = {}
    for q in data.get("questions", []):
        options, chosen = q["options"], set()
        while True:
            text = f"❓ **{q['question']}**\n\n" + "\n".join(
                f"{i + 1}. **{o['label']}**: {o.get('description', '')}" for i, o in enumerate(options)
            ) + tr("\n\nیا جوابت را تایپ کن.")
            rows = [[(("☑ " if i in chosen else "") + o["label"], str(i))] for i, o in enumerate(options)]
            if q.get("multiSelect"):
                rows.append([(tr("✅ ثبت"), "done")])
            value = await wait_button(chat, rows, to_messages(f"{chat.name}\n{text}"), text_ok=True)
            if value == "stop":
                return PermissionResultDeny(message=tr("کاربر کار را متوقف کرد."), interrupt=True)
            if value.startswith("text:"):
                answers[q["question"]] = value[5:]
                break
            if value == "done":
                if not chosen:
                    continue
                answers[q["question"]] = ", ".join(options[i]["label"] for i in sorted(chosen))
                break
            if not q.get("multiSelect"):
                answers[q["question"]] = options[int(value)]["label"]
                break
            chosen ^= {int(value)}
    return PermissionResultAllow(updated_input={**data, "answers": answers})


def permission_handler(chat: Chat):
    async def handler(tool, data, context):
        if chat.stopping:
            return PermissionResultDeny(message=tr("کاربر کار را متوقف کرد."), interrupt=True)
        if tool == "AskUserQuestion":
            return await ask_questions(chat, data)

        is_plan = tool == "ExitPlanMode"
        rules = [
            f"{r.tool_name}({r.rule_content})" if r.rule_content else r.tool_name
            for u in context.suggestions
            if u.type == "addRules" and u.behavior == "allow"
            for r in u.rules or []
        ]
        body = describe(tool, data)
        title = tr("📋 تأیید برنامه") if is_plan else tr("🔐 اجازهٔ {0}", tool)
        parts = to_messages(f"**{title}** · {chat.name}\n{body}")
        if len(parts) > 4:
            await send_file(to_document(title, [(tool, body)]), "request.html", tr("درخواست کامل؛ قبل از تأیید ببین"))
            parts = parts[:1]
        rows = [[(tr("✅ اجازه"), "y"), (tr("❌ رد"), "n")]]
        if rules and not is_plan:
            parts += to_messages(tr("«همیشه» این قانون را برای این پروژه ذخیره می‌کند:")) + code_blocks("\n".join(rules))
            rows.append([(tr("♾ همیشه در این پروژه"), "a")])
        value = await wait_button(chat, rows, parts)
        if value == "stop":
            return PermissionResultDeny(message=tr("کاربر کار را متوقف کرد."), interrupt=True)
        if value == "n":
            return PermissionResultDeny(message=tr("کاربر این کار را رد کرد."))
        if is_plan and saved.get("mode") == "plan":
            save_state(mode="default")
        updates = None
        if value == "a":
            updates = [
                replace(u, destination="localSettings")
                for u in context.suggestions
                if u.type == "addRules" and u.behavior == "allow"
            ]
        return PermissionResultAllow(updated_input=data, updated_permissions=updates)

    return handler


# ---------- running Claude ----------

def tool_line(block: ToolUseBlock) -> str:
    data = block.input or {}
    detail = next((str(data[k]) for k in ("command", "file_path", "pattern", "url", "query", "description")
                   if data.get(k)), "")
    return f"🔧 {block.name} <code>{html.escape(detail.splitlines()[0][:80] if detail else '')}</code>"


async def show_progress(chat: Chat, started: float):
    """A single message, edited with the latest tool calls and the elapsed time."""
    shown, edited = None, 0.0
    markup = keyboard([[(tr("⏹ توقف"), f"q:{chat.uid}")]])
    while True:
        body = "\n".join(chat.tools[-6:])
        text = "\n".join(filter(None, [
            rtl(tr("⏳ <b>در حال کار</b> · {0}", html.escape(chat.name))), body, f"⏱ {clock(started)}"]))
        try:
            await call(lambda: bot.send_chat_action(OWNER, "typing"), False)
            if chat.progress_id is None:
                message = await call(lambda: bot.send_message(
                    OWNER, text, parse_mode="HTML", disable_notification=True, reply_markup=markup), False)
                chat.progress_id = message.message_id
                shown, edited = body, time.monotonic()
            elif body != shown or time.monotonic() - edited > 20:
                await call(lambda: bot.edit_message_text(
                    text, chat_id=OWNER, message_id=chat.progress_id,
                    parse_mode="HTML", reply_markup=markup), False)
                shown, edited = body, time.monotonic()
        except Exception as e:
            log.debug("progress update skipped: %s", e)
        await asyncio.sleep(4)


async def finish_progress(chat: Chat, task: asyncio.Task):
    """Turn the progress message into a short log of what was done, or remove it."""
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    message_id, chat.progress_id = chat.progress_id, None
    if message_id is None:
        return
    try:
        if chat.tools:
            hidden = len(chat.tools) - 6
            lines = [rtl(tr("🧾 <b>کارهای انجام‌شده</b> ({0})", len(chat.tools))), *chat.tools[-6:]]
            if hidden > 0:
                lines.append(rtl(tr("و {0} مورد قبل‌تر", hidden)))
            await call(lambda: bot.edit_message_text(
                "\n".join(lines), chat_id=OWNER, message_id=message_id, parse_mode="HTML"), False)
        else:
            await call(lambda: bot.delete_message(OWNER, message_id), False)
    except Exception as e:
        log.debug("progress cleanup skipped: %s", e)


def clock(started: float) -> str:
    minutes, seconds = divmod(int(time.monotonic() - started), 60)
    return f"{minutes}:{seconds:02}"


def result_buttons(chat: Chat, prompt: str, failed: bool) -> InlineKeyboardMarkup:
    """Actions under a finished turn. They stay tied to that chat, not the selected one."""
    rows = []
    if chat is not current and chat.session:
        rows.append([(tr("↪️ رفتن به این چت"), f"s:{chat.session}")])
    if chat.session:
        first = (tr("🔁 تلاش دوباره"), f"y:{chat.session}:{token(prompt)}") if failed else (tr("▶️ ادامه بده"), f"k:{chat.session}")
        rows.append([first, (tr("📜 تاریخچه"), f"h:{chat.session}:0")])
    rows.append([(tr("🆕 چت جدید"), "n:new"), (tr("🏠 منو"), "n:menu")])
    return keyboard(rows)


async def run_turn(chat: Chat, prompt: str):
    chat.tools.clear()
    chat.stopping = False
    env = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}  # the process ends with each turn
    if CLAUDE_PROXY:
        env |= {"HTTPS_PROXY": CLAUDE_PROXY, "HTTP_PROXY": CLAUDE_PROXY}
    env |= accounts.env_for(chat.account)
    model = saved.get("model")
    speak = saved.get("speak", "voice")
    aloud = speech_ready() and (speak == "always" or speak == "voice" and isinstance(prompt, Spoken))
    options = ClaudeAgentOptions(
        cwd=chat.cwd,
        resume=chat.session,
        model=None if model in (None, "default") else model,
        permission_mode=saved.get("mode", "default"),
        can_use_tool=permission_handler(chat),
        system_prompt={"type": "preset", "preset": "claude_code"},
        setting_sources=["user", "project", "local"],
        cli_path=CLAUDE_CLI,
        env=env,
        stderr=lambda line: log.info("claude: %s", line),
    )
    started = time.monotonic()
    progress = asyncio.create_task(show_progress(chat, started))
    try:
        async with ClaudeSDKClient(options=options) as client:
            chat.client = client
            wants_summary = aloud and not prompt.startswith("/")
            await client.query(f"{prompt}\n\n{SPOKEN_PROMPT}" if wants_summary else str(prompt))
            replied, spoken, last = False, "", ""
            async for event in client.receive_response():
                if isinstance(event, SystemMessage) and event.subtype == "init":
                    chat.session = event.data.get("session_id") or chat.session
                    save_state(slash=event.data.get("slash_commands") or saved.get("slash", []))
                elif isinstance(event, AssistantMessage) and not event.parent_tool_use_id:
                    for block in event.content:
                        if isinstance(block, TextBlock) and block.text.strip():
                            replied = True
                            if match := SPOKEN.search(block.text):
                                spoken = match[1].strip()
                            text = SPOKEN.sub("\n", block.text).strip()
                            if not text:
                                continue
                            last = text
                            away = several_machines() and not cluster.active
                            await send(f"**{chat.name}**\n{text}" if away else text, quiet=True)
                        elif isinstance(block, ToolUseBlock):
                            chat.tools.append(tool_line(block))
                elif isinstance(event, ResultMessage):
                    chat.session = event.session_id or chat.session
                    save_state()
                    if chat.stopping:
                        status = tr("⏹ متوقف شد")
                    elif event.is_error:
                        status = tr("⚠️ با خطا تمام شد")
                        detail = "\n".join(event.errors or []) or event.result
                        if detail:
                            await send(detail)
                    else:
                        status = tr("✅ تمام شد")
                        if not replied and event.result:
                            await send(event.result)
                    await send(f"{status} · {chat.name} · ⏱ {clock(started)}\n💬 {session_title(chat)}",
                               result_buttons(chat, prompt, event.is_error and not chat.stopping))
                    if aloud and not chat.stopping:
                        words = tr("کار با خطا تمام شد. جزئیات را در متن ببین.") if event.is_error \
                            else speakable(spoken or last)
                        if words:
                            keep(asyncio.create_task(say_aloud(words)))
    finally:
        chat.client = None
        await finish_progress(chat, progress)


async def worker(chat: Chat):
    while chat.queue:
        prompt = chat.queue.pop(0)
        try:
            await run_turn(chat, prompt)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("turn failed")
            await send(tr("⚠️ اجرای کلاد خطا داد · {0}", chat.name))
            await send_html(code_blocks(f"{type(e).__name__}: {e}"), result_buttons(chat, prompt, True))


async def submit(prompt: str):
    chat = current
    if not Path(chat.cwd).is_dir():
        return await send(tr("⚠️ این پوشه دیگر وجود ندارد. با /cd یکی دیگر انتخاب کن."))
    chat.queue.append(prompt)
    if chat.busy:
        return await send(tr("🕓 در صف قرار گرفت (شمارهٔ {0}).", len(chat.queue)), quiet=True)
    chat.task = asyncio.create_task(worker(chat))


async def stop_chat(chat: Chat):
    chat.stopping = True
    chat.queue.clear()
    for future in list(chat.pending):
        if not future.done():
            future.set_result("stop")
    if chat.client:
        try:
            await asyncio.wait_for(chat.client.interrupt(), 10)
        except Exception as e:
            log.warning("interrupt failed: %s", e)
    if chat.task:
        done, _ = await asyncio.wait({chat.task}, timeout=15)
        if not done:
            chat.task.cancel()
            await send(tr("⏹ کار به‌اجبار متوقف شد."))


# ---------- history ----------

def find_session(session: str):
    """Look the session up in every account, starting with the current one."""
    for name in dict.fromkeys([current.account, *accounts.names()]):
        with accounts.using(name):
            if info := get_session_info(session):
                return name, info
    return current.account, None


def clean_title(summary: str | None) -> str:
    text = re.sub(r"\s*<spoken-req.*", "", summary or "", flags=re.S)
    return " ".join(text.split()) or tr("بدون عنوان")


def session_title(chat: Chat) -> str:
    if not chat.session:
        return tr("چت جدید (با اولین پیام شروع می‌شود)")
    try:
        with accounts.using(chat.account):
            info = get_session_info(chat.session, directory=chat.cwd) or get_session_info(chat.session)
    except Exception as e:
        log.debug("no title: %s", e)
        info = None
    title = clean_title(info and info.summary).replace("`", "").replace("*", "")
    return title if len(title) <= 60 else title[:59] + "…"


def sessions_of(account: str, **kwargs):
    with accounts.using(account):
        return list_sessions(**kwargs)


def entries(session: str, cwd: str, account: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    with accounts.using(account):
        messages = get_session_messages(session, directory=cwd)
    for m in messages:
        content = m.message.get("content") if isinstance(m.message, dict) else None
        if isinstance(content, list):
            content = "\n\n".join(b.get("text", "") for b in content if b.get("type") == "text")
        content = SPOKEN_REQUEST.sub("", SPOKEN.sub("\n", content or "")).strip()
        if not content or content.startswith(("<command-", "<local-command", "<system-reminder", "Caveat:")):
            continue
        who = tr("👤 تو") if m.type == "user" else tr("🤖 کلاد")
        if out and out[-1][0] == who:
            out[-1] = (who, out[-1][1] + "\n\n" + content)
        else:
            out.append((who, content))
    return out


async def show_history(chat: Chat, offset: int = 0):
    if not chat.session:
        return await send(tr("این چت هنوز تاریخچه‌ای ندارد. /sessions چت‌های قبلی را نشان می‌دهد."))
    items = entries(chat.session, chat.cwd, chat.account)
    end = max(len(items) - offset, 0)
    page = items[max(end - HISTORY_PAGE, 0) : end]
    if not page:
        return await send(tr("پیام دیگری نیست."))
    for i, (who, text) in enumerate(page):
        rows = []
        if i == len(page) - 1:
            if end > HISTORY_PAGE:
                rows.append([(tr("⬆️ قدیمی‌تر"), f"h:{chat.session}:{offset + HISTORY_PAGE}")])
            rows.append([(tr("📄 کل چت در یک فایل"), f"x:{chat.session}")])
        await send(f"**{who}**\n{text}", keyboard(rows) if rows else None, quiet=True, title=who)


async def export(session: str):
    account, info = find_session(session)
    items = entries(session, (info and info.cwd) or current.cwd, account)
    if not items:
        return await send(tr("تاریخچه‌ای پیدا نشد."))
    title = clean_title(info and info.summary)
    await send_file(to_document(title, items), "history.html", tr("📄 تاریخچهٔ کامل چت"))


def sessions_view(directory: str | None):
    items = sessions_of(current.account, directory=directory, limit=10)
    rows = []
    for s in items:
        mark = "🟢 " if s.session_id == current.session else ""
        label = clean_title(s.summary)[:45]
        where = f" · {Path(s.cwd).name}" if s.cwd and directory is None else ""
        rows.append([(f"{mark}{label}{where}", f"s:{s.session_id}")])
    rows.append([(tr("🆕 چت جدید"), "n:new"), (tr("🌐 همهٔ پروژه‌ها"), "n:all")] if directory else [(tr("🆕 چت جدید"), "n:new")])
    where = tr("پوشه: `{0}`", directory) if directory else tr("همهٔ پروژه‌ها")
    note = tr("جدیدترین اول؛ 🟢 یعنی چت فعال.") if items else tr("هنوز چتی اینجا نیست. پیام بفرست تا اولین چت شروع شود.")
    return tr("💬 **چت‌ها**\n{0}\n{1}", where, note), keyboard([*rows, BACK])


# ---------- folders ----------

def inside_root(path: Path) -> bool:
    return path.resolve().is_relative_to(ROOT)


def browse(path: Path, page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    note = ""
    try:
        dirs = sorted(
            (d for d in path.iterdir() if not d.name.startswith(".") and d.is_dir() and inside_root(d)),
            key=lambda d: d.name.lower(),
        )
    except OSError as e:
        dirs, note = [], f"\n⚠️ {html.escape(e.strerror or str(e))}"
    last = max((len(dirs) - 1) // PAGE, 0)
    page = min(max(page, 0), last)
    shown = [(f"📁 {d.name[:30]}", f"d:{token(str(d))}:0") for d in dirs[page * PAGE : (page + 1) * PAGE]]
    rows = [shown[i : i + 2] for i in range(0, len(shown), 2)]
    here = token(str(path))
    nav = []
    if page:
        nav.append((tr("▶️ قبلی"), f"d:{here}:{page - 1}"))
    if page < last:
        nav.append((tr("بعدی ◀️"), f"d:{here}:{page + 1}"))
    rows.append(nav)
    if path != ROOT:
        rows.append([(tr("⬆️ پوشهٔ بالاتر"), f"d:{token(str(path.parent))}:0")])
    rows.append([(tr("🚀 اجرای کلاد در همین پوشه"), f"r:{here}")])
    rows.append(BACK)
    text = f"{rtl(tr("📂 <b>انتخاب پوشه</b>"))}\n<code>{html.escape(str(path))}</code>{note}"
    return text, keyboard(rows)


async def open_folder(path: Path):
    select(str(path))
    await send_menu(tr("🚀 **پوشه عوض شد.** پیام بعدی یک چت جدید شروع می‌کند."))


# ---------- screens ----------

BACK = [("🏠 منو", "n:menu")]

# Always visible under the text box. Tapping one sends its label as a message.
KEYS = {
    "🏠 منو": "menu", "🆕 چت جدید": "new", "💬 چت‌ها": "sessions",
    "📂 پوشه‌ها": "cd", "📜 تاریخچه": "history", "⏹ توقف": "stop",
}
KEY_ACTIONS = {label: action for text, action in KEYS.items() for label in i18n.variants(text)}


def bottom_keys() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=tr(t)) for t in list(KEYS)[i : i + 3]] for i in (0, 3)],
        resize_keyboard=True, is_persistent=True,
        input_field_placeholder=tr("پرامپتت را بنویس..."),
    )


def menu_view(note: str = ""):
    chat = current
    state = tr("⏳ در حال کار") if chat.busy else tr("🟢 آماده")
    if chat.pending:
        state = tr("🔔 منتظر پاسخ تو")
    if chat.queue:
        state += tr("، {0} پیام در صف", len(chat.queue))
    model = saved.get("model", "default")
    lines = [
        *([note, ""] if note else []),
        tr("💬 **چت فعال:** {0}", session_title(chat)),
        f"📂 `{chat.cwd}`",
        f"🖥 {MACHINE} · 👤 {chat.account}",
        f"🧠 {tr(MODELS.get(model) or str(model))} · {tr(MODES[saved.get('mode', 'default')])}",
        tr("وضعیت: {0}", state),
    ]
    others = [c for c in chats if c.busy and c is not chat]
    if others:
        lines += ["", tr("**کارهای دیگر در حال اجرا:**")]
    rows = [[(tr("⏹ توقف کار"), f"q:{chat.uid}")] if chat.busy else []]
    rows += [[(f"⏳ {c.name}"[:50], f"j:{c.uid}")] for c in others]
    rows += [
        [(tr("💬 چت‌ها"), "n:sessions"), (tr("🆕 چت جدید"), "n:new")],
        [(tr("📜 تاریخچه"), "n:history"), (tr("📄 فایل کل چت"), "n:export")] if chat.session else [],
        [(tr("📂 پوشه‌ها"), "n:cd"), (tr("🗂 پروژه‌ها"), "n:projects")],
        [(tr("🖥 سیستم‌ها"), "n:machines"), (tr("👤 اکانت‌ها"), "n:account")],
        [(tr("🧠 مدل"), "n:model"), (tr("🔐 دسترسی"), "n:mode")],
        [(tr("🔊 صدا و یادآوری"), "n:voice"), (tr("⚡ دستورهای کلاد"), "n:slash")],
        [(tr("📚 راهنما"), "n:help"), (tr("🔄 به‌روزرسانی"), "n:menu")],
        [("🌐 زبان / Language", "n:language")],
    ]
    return "\n".join(lines), keyboard(rows)


def projects_view():
    recent = sessions_of(current.account, limit=200)
    paths = [p for p in dict.fromkeys(s.cwd for s in recent if s.cwd) if Path(p).is_dir()][:12]
    rows = [[(("🟢 " if p == current.cwd else "📁 ") + (Path(p).name or p), f"r:{token(p)}")] for p in paths]
    text = tr("🗂 **پروژه‌های اخیر**") if paths else tr("پروژه‌ای پیدا نشد. از «پوشه‌ها» یکی انتخاب کن.")
    return text, keyboard([*rows, [(tr("📂 همهٔ پوشه‌ها"), "n:cd")], BACK])


def machines_view():
    live = cluster.live()
    rows = [
        [InlineKeyboardButton(
            text=f"{'✅' if n == cluster.shared.active else '🟢' if n in live else '🔴'} {n}",
            callback_data=f"sw:{n}")]
        for n in sorted(cluster.seen)
    ]
    markup = InlineKeyboardMarkup(inline_keyboard=rows + keyboard([BACK]).inline_keyboard)
    return tr("🖥 **سیستم را انتخاب کن**\n✅ فعال، 🟢 آنلاین، 🔴 آفلاین\nافزودن سیستم: /add"), markup


async def account_view():
    names = accounts.names()
    env = {"HTTPS_PROXY": CLAUDE_PROXY, "HTTP_PROXY": CLAUDE_PROXY} if CLAUDE_PROXY else None
    states = await asyncio.gather(
        *(asyncio.to_thread(accounts.status, n, CLAUDE_CLI or "claude", env) for n in names))
    lines = [f"- `{n}`: {state}" for n, state in zip(names, states)]
    text = tr("👤 **اکانت‌های کلاد روی {0}**\n", MACHINE) + "\n".join(lines) + tr("\nتاریخچهٔ هر اکانت جداست. افزودن: /add")
    return text, keyboard([*[[(("✅ " if n == current.account else "") + n, f"a:{n}")] for n in names], BACK])


def choice_view(title: str, options: dict[str, str], kind: str, selected: str):
    rows = [[(("✅ " if k == selected else "") + v, f"{kind}:{k}")] for k, v in ((k, tr(v)) for k, v in options.items())]
    return title, keyboard([*rows, BACK])


def model_view():
    return choice_view(tr("🧠 **مدل** (از پیام بعدی)"), MODELS, "m", saved.get("model", "default"))


def mode_view():
    return choice_view(tr("🔐 **حالت دسترسی** (از پیام بعدی)"), MODES, "p", saved.get("mode", "default"))


def language_view():
    return choice_view(tr("🌐 **زبان بات را انتخاب کن**"), i18n.LANGUAGES, "l", i18n.lang)


async def set_language(code: str):
    i18n.use(code)
    save_state(lang=code)
    if cluster:
        await cluster.update(lang=code)
    await publish_commands()
    await send_keyboard()
    await send_menu()


async def publish_commands():
    await call(lambda: bot.set_my_commands(
        [BotCommand(command=c, description=tr(d)) for c, d in COMMANDS.items()]))


def speech_view():
    text, markup = choice_view(
        tr("🔊 **جواب صوتی و یادآوری**\nکلاد خلاصهٔ جواب را با ویس هم می‌گوید؛ متن کامل همیشه می‌آید."),
        SPEAK, "w", saved.get("speak", "voice"))
    if not speech_ready():
        text += tr("\n⚠️ موتور گفتار روی این سیستم نصب نیست. `./install.sh` را دوباره بزن.")
    on = saved.get("remind", True)
    row = keyboard([[(tr("⏰ یادآوری تأیید: {0}", tr("✅ روشن") if on else tr("❌ خاموش")), "wr")]]).inline_keyboard
    markup.inline_keyboard[-1:-1] = row
    return text, markup


def slash_view(page: int = 0):
    """Claude's own commands and skills, as reported by the last run on this machine."""
    known = [c.lstrip("/") for c in saved.get("slash", []) if c.lstrip("/") not in COMMANDS]
    names = sorted(dict.fromkeys(known or ["compact"]))
    last = (len(names) - 1) // PAGE
    page = min(max(page, 0), last)
    shown = [(f"/{n}"[:40], f"z:{token(n)}") for n in names[page * PAGE : (page + 1) * PAGE]]
    rows = [shown[i : i + 2] for i in range(0, len(shown), 2)]
    nav = [(tr("▶️ قبلی"), f"n:slash:{page - 1}")] if page else []
    if page < last:
        nav.append((tr("بعدی ◀️"), f"n:slash:{page + 1}"))
    hint = "" if known else tr("\nفهرست کامل بعد از اولین پرامپت پر می‌شود.")
    return (tr("⚡ **دستورها و skillهای کلاد**\n"
            "یکی را انتخاب کن، یا همراه توضیح تایپ کن؛ مثل `/compact فقط تصمیم‌ها را نگه دار`{0}", hint)), keyboard([*rows, nav, BACK])


async def view(name: str, arg: str = ""):
    """Build a screen by name, or return None for an unknown one."""
    match name:
        case "menu": return menu_view()
        case "language": return language_view()
        case "help": return tr(HELP), keyboard([BACK])
        case "sessions": return sessions_view(current.cwd)
        case "all": return sessions_view(None)
        case "projects": return projects_view()
        case "machines": return machines_view()
        case "account": return await account_view()
        case "model": return model_view()
        case "mode": return mode_view()
        case "voice": return speech_view()
        case "slash": return slash_view(int(arg or 0))
    return None


async def show(screen, message: Message | None = None):
    """Replace the tapped message with a screen, or send a new one."""
    text, markup = screen
    parts = to_messages(text)
    if message and len(parts) == 1:
        try:
            await message.edit_text(parts[0], reply_markup=markup, parse_mode="HTML")
            return
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                return
    await send_html(parts, markup)


async def send_menu(note: str = "", message: Message | None = None):
    await show(menu_view(note), message)


async def act(name: str, message: Message | None = None):
    """Run a menu action, whether it came from a command, a key or a button."""
    if name == "new":
        select(current.cwd)
        await send_menu(tr("🆕 **چت جدید آماده است.** اولین پیامت را بفرست."))
    elif name == "history":
        await show_history(current)
    elif name == "export":
        if current.session:
            await export(current.session)
        else:
            await send(tr("این چت هنوز تاریخچه‌ای ندارد."))
    elif name == "stop":
        await stop_current(current)
    elif name == "cd":
        path = Path(current.cwd)
        text, markup = browse(path if path.is_dir() and inside_root(path) else ROOT)
        if message:
            await message.edit_text(text, reply_markup=markup, parse_mode="HTML")
        else:
            await send_html([text], markup)


async def stop_current(chat: Chat):
    if not chat.busy:
        return await send_menu(tr("کاری در این چت در حال اجرا نیست."))
    await send(tr("⏹ در حال توقف..."), quiet=True)
    await stop_chat(chat)


async def send_keyboard():
    await call(lambda: bot.send_message(
        OWNER, rtl(tr("⌨️ دکمه‌های سریع پایین صفحه فعال شد.")), reply_markup=bottom_keys(), disable_notification=True))
    save_state(keys=i18n.lang)


# ---------- commands ----------

HELP = """📚 **راهنما**

هر متنی بفرستی، پرامپت حساب می‌شود و در **چت فعال** اجرا می‌شود. ویس، عکس و فایل هم می‌توانی بفرستی. ویس اول به متن تبدیل می‌شود و بعد از تأیید تو اجرا می‌شود.

**کار با چت**
- /menu: چت فعال، وضعیت و همهٔ دکمه‌ها
- /new: چت جدید در همین پوشه
- /sessions: چت‌های این پوشه
- /history: تاریخچهٔ چت فعال
- /export: کل چت در یک فایل راست‌چین
- /stop: توقف کار فعلی

**پوشه و پروژه**
- /cd: رفتن بین پوشه‌ها
- /projects: پروژه‌های اخیر
- /file: گرفتن فایل، مثل `/file src/main.py`

**سیستم و اکانت**
- /machines: سوییچ بین سیستم‌ها
- /account: سوییچ بین اکانت‌های کلاد
- /add: افزودن سیستم یا اکانت

**تنظیمات**
- /model: مدل
- /mode: حالت دسترسی
- /voice: جواب صوتی و یادآوری تأیید
- /claude: دستورها و skillهای خود کلاد
- /status: وضعیت و اتصال
- /channel: کانال اطلاع‌رسانی
- /language: زبان بات"""

COMMANDS = {
    "menu": "منوی اصلی و چت فعال",
    "cd": "رفتن به پوشهٔ دیگر", "projects": "پروژه‌های اخیر", "new": "چت جدید",
    "sessions": "چت‌های قبلی", "history": "تاریخچهٔ چت فعال", "export": "خروجی کامل چت",
    "machines": "سوییچ بین سیستم‌ها", "account": "سوییچ بین اکانت‌ها", "add": "افزودن سیستم یا اکانت",
    "stop": "توقف کار فعلی", "status": "وضعیت", "model": "انتخاب مدل", "mode": "حالت دسترسی",
    "voice": "جواب صوتی و یادآوری", "claude": "دستورهای کلاد",
    "file": "دریافت فایل", "channel": "کانال اطلاع‌رسانی", "language": "تغییر زبان", "help": "راهنما",
}


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await send_keyboard()
    await send_menu(tr("👋 **سلام!** پیام بفرست تا کلاد شروع کند."))


@dp.message(Command("menu", "help", "sessions", "projects", "machines", "account", "mode", "claude", "voice", "language"))
async def cmd_screen(message: Message, command: CommandObject):
    name = "slash" if command.command == "claude" else command.command
    await show(await view(name))


@dp.message(Command("new", "history", "export", "stop"))
async def cmd_action(message: Message, command: CommandObject):
    await act(command.command)


@dp.message(F.text.in_(KEY_ACTIONS))
async def on_key(message: Message):
    name = KEY_ACTIONS[message.text or ""]
    if screen := await view(name):
        await show(screen)
    else:
        await act(name)


@dp.message(Command("cd"))
async def cmd_cd(message: Message, command: CommandObject):
    if command.args:
        path = (Path(current.cwd) / Path(command.args.strip()).expanduser()).resolve()
        if not path.is_dir() or not inside_root(path):
            return await send(tr("⚠️ این پوشه پیدا نشد یا خارج از مسیر مجاز است."))
    else:
        path = Path(current.cwd)
        path = path if path.is_dir() and inside_root(path) else ROOT
    text, markup = browse(path)
    await send_html([text], markup)


@dp.message(Command("add"))
async def cmd_add(message: Message):
    await send(tr("**اضافه کردن سیستم جدید**\n"
            "پروژه را روی آن سیستم کپی کن و `./install.sh` را بزن. گزینهٔ «بات روی سیستم دیگری فعال است» را انتخاب کن و همین توکن را وارد کن.\n"
            "شناسهٔ مالک: `{0}`\n"
            "\n"
            "**اضافه کردن اکانت کلاد به یک سیستم**\n"
            "در ترمینال همان سیستم، داخل پوشهٔ پروژه:\n"
            "```bash\n"
            ".venv/bin/python accounts.py add work\n"
            "```", OWNER))


@dp.message(Command("status"))
async def cmd_status(message: Message):
    lines = [
        tr("📊 **وضعیت**"),
        tr("- سیستم: `{0}`", MACHINE),
        tr("- اکانت: `{0}`", current.account),
        tr("- پوشه: `{0}`", current.cwd),
        tr("- چت: {0}", session_title(current)),
        *([tr("- شناسه: `{0}`", current.session)] if current.session else []),
        tr("- این چت: {0}", tr("⏳ در حال کار") if current.busy else tr("🟢 آماده"))
        + (tr("، {0} پیام در صف", len(current.queue)) if current.queue else ""),
        tr("- مدل: {0}", tr(MODELS.get(saved.get('model', 'default')) or str(saved.get('model')))),
        tr("- دسترسی: {0}", tr(MODES[saved.get('mode', 'default')])),
        tr("- اتصال کلاد: {0}", '✅' if await claude_reachable() else tr("❌ در دسترس نیست")),
    ]
    others = [c.name for c in chats if c.busy and c is not current]
    if others:
        lines.append(tr("- کارهای دیگر در حال اجرا: {0}", ', '.join(others)))
    await send("\n".join(lines), keyboard([BACK]))


@dp.message(Command("model"))
async def cmd_model(message: Message, command: CommandObject):
    if command.args:
        save_state(model=command.args.strip())
        return await send(tr("مدل: `{0}`", command.args.strip()))
    await show(model_view())


@dp.message(Command("file"))
async def cmd_file(message: Message, command: CommandObject):
    path = (Path(current.cwd) / Path((command.args or "").strip()).expanduser()).resolve()
    if not command.args or not path.is_file() or not inside_root(path):
        return await send(tr("مسیر فایل را بنویس، مثلاً: `/file src/main.py`"))
    if path.stat().st_size > 50_000_000:
        return await send(tr("⚠️ فایل بزرگ‌تر از ۵۰ مگابایت است."))
    await call(lambda: bot.send_document(OWNER, FSInputFile(path)))


@dp.message(Command("channel"))
async def cmd_channel(message: Message, command: CommandObject):
    global awaiting_channel
    if (command.args or "").strip() == "off":
        awaiting_channel = False
        await cluster.update(alert_chat=0)
        return await send(tr("اطلاع‌رسانی‌ها به همین چت می‌آید."))
    awaiting_channel = True
    await send(tr("۱. بات را در کانالت ادمین کن (با اجازهٔ ارسال پیام).\n"
            "۲. یک پست از همان کانال را اینجا فوروارد کن.\n"
            "\n"
            "برای لغو: `/channel off`"))


@dp.message(lambda m: awaiting_channel and m.forward_origin and m.forward_origin.type == "channel")
async def on_channel_forward(message: Message):
    global awaiting_channel
    channel = message.forward_origin.chat  # type: ignore[union-attr]
    try:
        await call(lambda: bot.send_message(channel.id, rtl(tr("✅ اطلاع‌رسانی سیستم به این کانال وصل شد."))))
    except Exception as e:
        return await send(tr("⚠️ بات نمی‌تواند در این کانال بنویسد: {0}", e))
    awaiting_channel = False
    await cluster.update(alert_chat=channel.id)
    await send(tr("✅ هشدارها به کانال «{0}» می‌رود. خروجی کلاد همین‌جا می‌ماند.", channel.title))


@dp.message(F.document | F.photo)
async def on_file(message: Message):
    item = message.document or message.photo[-1]  # type: ignore[index]
    if (item.file_size or 0) > 20_000_000:
        return await send(tr("⚠️ بات‌ها فقط فایل تا ۲۰ مگابایت را می‌توانند دریافت کنند."))
    name = Path((message.document and message.document.file_name) or "photo.jpg").name
    folder = DATA / "uploads"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex[:8]}-{name}"
    await call(lambda: bot.download(item, destination=path))
    await submit_checked(message, tr("{0}\n\nفایل پیوست: {1}", message.caption or tr("این فایل را بررسی کن."), path))


@dp.message(F.voice | F.audio)
async def on_voice(message: Message):
    item = message.voice or message.audio
    assert item
    if (item.file_size or 0) > 20_000_000 or item.duration > VOICE_MAX:
        return await send(tr("⚠️ ویس باید کمتر از {0} دقیقه و ۲۰ مگابایت باشد.", VOICE_MAX // 60))
    if importlib.util.find_spec("faster_whisper") is None:
        return await send(tr("⚠️ تبدیل ویس روی این سیستم نصب نیست. `./install.sh` را دوباره بزن."))
    status = await send(
        tr("🎙 در حال تبدیل ویس به متن...") if voice.installed()
        else tr("🎙 اولین ویس است؛ مدل تشخیص گفتار دانلود می‌شود (حدود ۱.۶ گیگابایت)..."), quiet=True)
    folder = DATA / "uploads"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / f"voice-{uuid.uuid4().hex}"
    try:
        await call(lambda: bot.download(item, destination=path))
        async with voice_lock:  # one at a time; the model needs a lot of memory
            text = await transcribe(path)
    except Exception as e:
        log.exception("voice failed")
        return await send(tr("⚠️ تبدیل ویس انجام نشد: {0}\nدوباره بفرست یا متنش را تایپ کن.", type(e).__name__))
    finally:
        path.unlink(missing_ok=True)
        try:
            await call(lambda: bot.delete_message(OWNER, status.message_id), False)  # type: ignore[union-attr]
        except Exception as e:
            log.debug("voice status cleanup skipped: %s", e)
    if not text:
        return await send(tr("🎙 حرفی در این ویس تشخیص داده نشد."))
    # Speech recognition makes mistakes, so nothing runs before the owner has read it.
    markup = keyboard([[(tr("▶️ اجرا"), f"v:{token(text)}"), (tr("❌ لغو"), "vx")]])
    if len(text) <= 256:
        markup.inline_keyboard.append(
            [InlineKeyboardButton(text=tr("📋 کپی برای اصلاح"), copy_text=CopyTextButton(text=text))])
    await send(tr("🎙 **متن ویس**\n{0}\n\n💬 {1}\nاگر اشتباهی دارد، متن درست را تایپ کن.", text, session_title(current)), markup)


async def transcribe(path: Path) -> str:
    return json.loads(await voice_process(str(path)))["text"]


async def voice_process(*args: str, stdin: str = "") -> bytes:
    process = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(voice.__file__)), *args, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(process.communicate(stdin.encode()), 1800)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode:
        raise RuntimeError(err.decode(errors="replace")[-500:] or f"exit {process.returncode}")
    return out


async def submit_checked(message: Message, prompt: str):
    """Ask first when a prompt is old or was written while another machine was active."""
    sent = message.date.timestamp()
    if time.time() - sent <= STALE_AFTER and not (cluster and sent < cluster.taken_over_at):
        return await submit(prompt)
    await send(
        tr("🕰 این پیام وقتی سیستم در دسترس نبود یا سیستم دیگری فعال بود رسیده:\n"
            "\n"
            "{0}\n"
            "\n"
            "در `{1}` روی {2} اجرا شود؟", prompt, current.cwd, MACHINE),
        keyboard([[(tr("▶️ اجرا"), f"o:{token(prompt)}")]]),
    )


@dp.message(F.text)
async def on_text(message: Message):
    text = message.text or ""
    if current.waiter and not current.waiter.done() and not text.startswith("/"):
        current.waiter.set_result("text:" + text)
        return
    await submit_checked(message, text)


@dp.message()
async def on_other(message: Message):
    await send(tr("این نوع پیام پشتیبانی نمی‌شود. متن، ویس، عکس یا فایل بفرست."))


@dp.callback_query()
async def on_button(query: CallbackQuery):
    data = query.data or ""
    kind, _, rest = (data[5:] if data[4:5] == "|" else data).partition(":")
    arg, _, extra = rest.partition(":")
    note, target = None, None
    message = query.message if isinstance(query.message, Message) else None

    if kind == "b":
        future = buttons.get(arg)
        if future and not future.done():
            future.set_result(extra)
            note = tr("ثبت شد")
        else:
            note = tr("این درخواست دیگر فعال نیست.")
    elif kind in ("q", "j"):
        target = next((c for c in chats if c.uid == arg and c.busy), None)
        note = None if target else tr("این کار دیگر در حال اجرا نیست.")
    elif kind in ("k", "y") and any(c.busy and c.session == arg for c in chats):
        note = tr("این چت همین حالا در حال کار است.")
    elif kind in ("d", "r", "o", "v", "z", "zz") and arg not in tokens or kind == "y" and extra not in tokens:
        note = tr("این دکمه منقضی شده. دستور را دوباره بفرست.")
    try:
        await query.answer(note)
    except Exception as e:
        log.debug("callback answer failed: %s", e)
    if note:
        return

    if kind == "n":
        if screen := await view(arg, extra):
            await show(screen, message)
        else:
            await act(arg, message)
    elif kind == "q" and target:
        await stop_current(target)
    elif kind == "j" and target:
        global current
        current = target
        save_state()
        await send_menu(tr("↪️ **چت فعال عوض شد.**"), message)
    elif kind in ("k", "y"):
        account, info = find_session(arg)
        if not info:
            return await send(tr("⚠️ این چت پیدا نشد."))
        select(info.cwd or current.cwd, arg, account)
        await submit(tokens[extra] if kind == "y" else tr("ادامه بده"))
    elif kind == "z":
        name = tokens[arg]
        await show((tr("⚡ `/{0}`\nدر چت فعال اجرا شود؟\n💬 {1}", name, session_title(current)),
                    keyboard([[(tr("▶️ اجرا"), f"zz:{arg}"), (tr("⬅️ برگشت"), "n:slash")]])), message)
    elif kind in ("v", "vx"):
        if message:
            await message.edit_reply_markup(reply_markup=None)
        if kind == "vx":
            return await send(tr("❌ ویس لغو شد."), quiet=True)
        text = tokens.pop(arg)
        if current.waiter and not current.waiter.done():
            current.waiter.set_result("text:" + text)
        else:
            await submit(Spoken(text))
    elif kind == "zz":
        await submit(f"/{tokens[arg]}")
    elif kind == "d":
        text, markup = browse(Path(tokens[arg]), int(extra or 0))
        try:
            await query.message.edit_text(text, reply_markup=markup, parse_mode="HTML")  # type: ignore[union-attr]
        except TelegramBadRequest:
            await send_html([text], markup)
    elif kind == "r":
        path = Path(tokens[arg])
        if path.is_dir():
            await open_folder(path)
        else:
            await send(tr("⚠️ این پوشه دیگر وجود ندارد."))
    elif kind == "o":
        await submit(tokens.pop(arg))
    elif kind == "s":
        account, info = find_session(arg)
        if not info:
            return await send(tr("⚠️ این چت پیدا نشد."))
        select(info.cwd or current.cwd, arg, account)
        await send_menu(tr("↩️ **چت انتخاب شد.** پیام بعدی همین را ادامه می‌دهد."), message)
    elif kind == "h":
        account, info = find_session(arg)
        await show_history(Chat((info and info.cwd) or current.cwd, arg, account), int(extra or 0))
    elif kind == "x":
        await export(arg)
    elif kind == "a" and arg in accounts.names():
        if arg != current.account:
            select(current.cwd, None, arg)
        await send_menu(tr("👤 **اکانت فعال: {0}**", arg), message)
    elif kind == "m" and arg in MODELS:
        save_state(model=arg)
        await show(model_view(), message)
    elif kind == "l" and arg in i18n.LANGUAGES:
        await set_language(arg)
    elif kind == "w" and arg in SPEAK:
        save_state(speak=arg)
        await show(speech_view(), message)
    elif kind == "wr":
        save_state(remind=not saved.get("remind", True))
        await show(speech_view(), message)
    elif kind == "p" and arg in MODES:
        save_state(mode=arg)
        await show(mode_view(), message)


# ---------- monitoring ----------

async def claude_reachable() -> bool:
    try:
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout) as http:
            async with http.get("https://api.anthropic.com/api/hello", proxy=CLAUDE_PROXY) as r:
                return r.status == 200
    except Exception:
        return False


async def telegram_reachable() -> bool:
    try:
        await bot.get_me(request_timeout=10)
        return True
    except Exception:
        return False


async def ping_healthcheck():
    if not HEALTH_URL:
        return
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
            async with http.get(HEALTH_URL):
                pass
    except Exception as e:
        log.debug("healthcheck ping failed: %s", type(e).__name__)


def power() -> tuple[bool, int] | None:
    """(plugged in, battery percent), or None when there is no battery."""
    if sys.platform.startswith("linux"):
        for supply in Path("/sys/class/power_supply").glob("BAT*"):
            try:
                state = (supply / "status").read_text().strip()
                return state != "Discharging", int((supply / "capacity").read_text())
            except (OSError, ValueError):
                continue
        return None
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
        percent = out.split("%")[0].split()[-1]
        return "AC Power" in out, int(percent)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def span(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes < 1:
        return tr("کمتر از یک دقیقه")
    hours, minutes = divmod(minutes, 60)
    return tr("{0} ساعت و {1} دقیقه", hours, minutes) if hours else tr("{0} دقیقه", minutes)


class Monitor:
    """Tracks transitions so each problem is reported once, and once on recovery."""

    def __init__(self):
        self.telegram_down: float | None = None
        self.claude_fails = 0
        self.last = time.time()
        self.plugged: bool | None = None
        self.low = False

    async def step(self, now: float, telegram: bool, claude: bool, battery=None):
        gap = now - self.last
        self.last = now
        if not telegram:
            self.telegram_down = self.telegram_down or now
            return  # nothing can be sent now; it is reported on recovery
        save_state(heartbeat=now)
        if cluster:
            shared = cluster.shared
            save_state(cluster=[shared.epoch, shared.active, shared.alert_chat, shared.lang], lang=i18n.lang)
        if self.telegram_down:
            await alert(tr("🔌 اتصال سیستم به تلگرام حدود {0} قطع بود و دوباره وصل شد.", span(now - self.telegram_down)))
            self.telegram_down = None
        elif gap > CHECK_EVERY + 90:
            await alert(tr("😴 سیستم حدود {0} در خواب یا بی‌پاسخ بود و دوباره فعال شد.", span(gap)))

        if claude:
            if self.claude_fails >= 2:
                await alert(tr("✅ اتصال به کلاد دوباره برقرار شد."))
            self.claude_fails = 0
        else:
            self.claude_fails += 1
            if self.claude_fails == 2:
                await alert(tr("⚠️ سیستم به سرور کلاد دسترسی ندارد. VPN را بررسی کن."))

        if battery:
            plugged, percent = battery
            if self.plugged is not None and plugged != self.plugged:
                await alert(tr("🔌 سیستم به برق وصل شد.") if plugged else tr("🔋 سیستم از برق جدا شد. شارژ: {0}٪", percent))
            self.plugged = plugged
            low = not plugged and percent <= 20
            if low and not self.low:
                await alert(tr("🪫 شارژ سیستم کم است: {0}٪", percent))
            self.low = low


async def monitor_loop():
    monitor = Monitor()
    while True:
        await asyncio.sleep(CHECK_EVERY)
        try:
            telegram, claude, battery = await asyncio.gather(
                telegram_reachable(), claude_reachable(), asyncio.to_thread(power))
            if telegram:
                await ping_healthcheck()
            await monitor.step(time.time(), telegram, claude, battery)
        except Exception:
            log.exception("monitor step failed")


# ---------- main ----------

async def main():
    global bot, cluster
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    bot_token = CONF.get("TELEGRAM_BOT_TOKEN")
    if not bot_token or not OWNER:
        sys.exit(tr("تنظیمات کامل نیست. اول اجرا کن: uv run setup.py"))
    if not CLAUDE_CLI:
        sys.exit(tr("دستور claude پیدا نشد. Claude Code را نصب کن یا CLAUDE_CLI را در .env بگذار."))
    proxy = CONF.get("TELEGRAM_PROXY")
    bot = Bot(bot_token, session=AiohttpSession(proxy=proxy) if proxy else None)
    load_state()
    keep_awake()

    tasks: set[asyncio.Task] = set()

    def handle(update):
        task = asyncio.create_task(dispatch(update))
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    cluster = Cluster(bot, MACHINE, OWNER, handle, alert, announce,
                      Shared(*saved["cluster"]) if saved.get("cluster") else None)

    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)
    services = [asyncio.create_task(c) for c in (startup(), cluster.run(), monitor_loop())]
    try:
        await stop.wait()
    finally:
        for task in [*services, *(c.task for c in chats if c.task), *tasks]:
            task.cancel()
        try:
            async with asyncio.timeout(8):
                await alert(tr("🔴 بات روی این سیستم خاموش شد."), forever=False)
                await cluster.leave()
        except Exception as e:
            log.warning("shutdown notice failed: %s", e)
        await bot.session.close()


def keep_awake():
    """Prevent automatic sleep for as long as this process lives (not on lid close)."""
    pid = str(os.getpid())
    if sys.platform == "darwin":
        command = ["/usr/bin/caffeinate", "-is", "-w", pid]
    elif shutil.which("systemd-inhibit"):
        command = ["systemd-inhibit", "--what=idle:sleep", "--who=claude-tg", "--why=Telegram bot",
                   "tail", f"--pid={pid}", "-f", "/dev/null"]
    else:
        return
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        log.warning("cannot prevent sleep: %s", e)


async def dispatch(update):
    try:
        await dp.feed_update(bot, update)
    except Exception:
        log.exception("update failed")


async def announce():
    """Called each time this machine starts receiving messages."""
    if saved.get("keys") != i18n.lang:
        await send_keyboard()
    if several_machines():
        await send_menu(tr("🎛 **کنترل روی {0} است**", MACHINE))


async def startup():
    await call(lambda: bot.delete_webhook())
    await publish_commands()
    last = saved.get("heartbeat")
    offline = tr("\nآخرین فعالیت قبلی: {0} پیش", span(time.time() - last)) if last else ""
    await alert(tr("🟢 {0} آنلاین شد و بات آماده است.{1}", MACHINE, offline))
    save_state(heartbeat=time.time())
    if cluster.active:
        await send_menu()


if __name__ == "__main__":
    asyncio.run(main())
