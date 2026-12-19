"""
HaRo Guard — Complete main.py (A to Z)
Features:
  • Owner auth (password / session / rate-limit)
  • Multi-bot manager (start/stop/restart/recover/encrypt)
  • Font styles (14 styles, per-bot default)
  • Welcome & Goodbye (bot default + per-group override)
  • Rules, Filters, Notes
  • Warnings (with auto-ban threshold)
  • Moderation: ban / unban / kick / mute / unmute / purge / pin / unpin
  • Anti-flood, Anti-link
  • AI auto-reply (OpenAI-compatible, mention-triggered)
  • Website API for ALL settings
"""

import os, sys, asyncio, logging, time, re, hmac as _hmac
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Tuple, List

import httpx
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from passlib.hash import bcrypt
from cryptography.fernet import Fernet
from itsdangerous import URLSafeTimedSerializer

from sqlalchemy import (
    create_engine, Column, Integer, String, DateTime, Text, Boolean,
    BigInteger, func,
)
from sqlalchemy.orm import declarative_base, sessionmaker

from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus

# ============================================================
# ENV
# ============================================================
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
)
log = logging.getLogger("haro")
BASE = Path(__file__).parent


def _require(name: str) -> str:
    v = os.getenv(name, "").strip()
    if not v:
        sys.exit(f"❌ Missing env: {name}")
    return v


ENCRYPTION_KEY = _require("ENCRYPTION_KEY").encode()
try:
    FERNET = Fernet(ENCRYPTION_KEY)
except Exception as e:
    sys.exit(f"❌ ENCRYPTION_KEY invalid ({e})")

OWNER_PASSWORD_HASH = os.getenv("OWNER_PASSWORD_HASH", "").strip()
OWNER_PASSWORD_PLAIN = os.getenv("OWNER_PASSWORD", "").strip()
if not OWNER_PASSWORD_HASH and not OWNER_PASSWORD_PLAIN:
    sys.exit("❌ Set OWNER_PASSWORD or OWNER_PASSWORD_HASH in env")

SESSION_SECRET = _require("SESSION_SECRET")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE / 'haro.db'}")
SESSION_MAX_AGE = int(os.getenv("SESSION_MAX_AGE", "86400"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"

# ============================================================
# DATABASE
# ============================================================
engine = create_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()


class BotRow(Base):
    __tablename__ = "bots"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255))
    username = Column(String(255))
    telegram_id = Column(BigInteger, unique=True, nullable=False)
    token_encrypted = Column(Text, nullable=False)

    # defaults (apply to all groups unless overridden)
    font_style = Column(String(50), default="bold")
    welcome_message = Column(Text, nullable=True)
    goodbye_message = Column(Text, nullable=True)
    rules_text = Column(Text, nullable=True)

    # AI settings
    ai_enabled = Column(Boolean, default=False)
    ai_provider = Column(String(100), nullable=True)
    ai_base_url = Column(String(500), nullable=True)
    ai_api_key_encrypted = Column(Text, nullable=True)
    ai_model = Column(String(200), nullable=True)
    ai_system_prompt = Column(Text, nullable=True)
    ai_temperature = Column(String(20), default="0.7")
    ai_max_tokens = Column(Integer, default=256)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class GroupSetting(Base):
    __tablename__ = "group_settings"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    chat_title = Column(String(500), nullable=True)

    # per-group overrides
    welcome_message = Column(Text, nullable=True)
    goodbye_message = Column(Text, nullable=True)
    rules_text = Column(Text, nullable=True)

    # protection
    antiflood_enabled = Column(Boolean, default=False)
    antiflood_limit = Column(Integer, default=10)
    antiflood_window = Column(Integer, default=10)
    antilink_enabled = Column(Boolean, default=False)
    ai_enabled = Column(Boolean, default=False)

    warn_limit = Column(Integer, default=3)

    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Filter(Base):
    __tablename__ = "filters"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    keyword = Column(String(200), index=True)
    response = Column(Text)


class Note(Base):
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    name = Column(String(100), index=True)
    content = Column(Text)


class Warning(Base):
    __tablename__ = "warnings"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    username = Column(String(200), nullable=True)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class BlacklistWord(Base):
    __tablename__ = "blacklist_words"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    word = Column(String(200), index=True)


Base.metadata.create_all(engine)

# ============================================================
# CRYPTO
# ============================================================
def encrypt(s: str) -> bytes:
    return FERNET.encrypt(s.encode())


def decrypt(b: bytes) -> str:
    return FERNET.decrypt(b).decode()


def verify_password(pwd: str) -> bool:
    if OWNER_PASSWORD_HASH:
        try:
            return bcrypt.verify(pwd, OWNER_PASSWORD_HASH)
        except Exception:
            return False
    return _hmac.compare_digest(pwd, OWNER_PASSWORD_PLAIN)

# ============================================================
# FONT STYLES
# ============================================================
def _build(upper, lower, digit=None):
    m = {}
    for i in range(26):
        m[chr(65 + i)] = chr(upper + i)
        m[chr(97 + i)] = chr(lower + i)
    if digit:
        for i in range(10):
            m[chr(48 + i)] = chr(digit + i)
    return m


STYLES = {
    "bold":           _build(0x1D400, 0x1D41A, 0x1D7CE),
    "italic":         _build(0x1D434, 0x1D44E),
    "bold_italic":    _build(0x1D468, 0x1D482),
    "monospace":      _build(0x1D670, 0x1D68A, 0x1D7F6),
    "script":         _build(0x1D49C, 0x1D4B6),
    "bold_script":    _build(0x1D4D0, 0x1D4EA),
    "fraktur":        _build(0x1D504, 0x1D51E),
    "double_struck":  _build(0x1D538, 0x1D552, 0x1D7D8),
    "sans_bold":      _build(0x1D5D4, 0x1D5EE, 0x1D7EC),
    "sans_italic":    _build(0x1D608, 0x1D622, 0x1D7E2),
}
for k, v in {"B": "ℬ", "E": "ℰ", "F": "ℱ", "H": "ℋ", "I": "ℐ",
             "L": "ℒ", "M": "ℳ", "R": "ℛ", "e": "ℯ", "g": "ℊ", "o": "ℴ"}.items():
    STYLES["script"][k] = v
    STYLES["bold_script"][k] = v
for k, v in {"C": "ℭ", "H": "ℌ", "I": "ℑ", "R": "ℜ", "Z": "ℨ"}.items():
    STYLES["fraktur"][k] = v
for k, v in {"C": "ℂ", "H": "ℍ", "N": "ℕ", "P": "ℙ", "Q": "ℚ",
             "R": "ℝ", "Z": "ℤ"}.items():
    STYLES["double_struck"][k] = v

COMBINING = {"underline": "\u0332", "strikethrough": "\u0336", "overline": "\u0305"}


def _fullwidth(text):
    out = []
    for ch in text:
        c = ord(ch)
        if 0x21 <= c <= 0x7E:
            out.append(chr(c + 0xFEE0))
        elif ch == " ":
            out.append("\u3000")
        else:
            out.append(ch)
    return "".join(out)


def _smallcaps(text):
    m = {"a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ",
         "g": "ɢ", "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ",
         "m": "ᴍ", "n": "ɴ", "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ",
         "s": "s", "t": "ᴛ", "u": "ᴜ", "v": "ᴠ", "w": "ᴡ", "x": "x",
         "y": "ʏ", "z": "ᴢ"}
    return "".join(m.get(ch.lower(), ch) for ch in text)


def _circle(text):
    out = []
    for ch in text:
        c = ord(ch)
        if 65 <= c <= 90:   out.append(chr(0x24B6 + c - 65))
        elif 97 <= c <= 122: out.append(chr(0x24D0 + c - 97))
        elif 48 <= c <= 57:  out.append(chr(0x2460 + c - 49))
        else: out.append(ch)
    return "".join(out)


AVAILABLE_STYLES = sorted(
    list(STYLES.keys()) + list(COMBINING.keys())
    + ["fullwidth", "small_caps", "circle"]
)


def transform(text: str, style: str) -> str:
    if not text:
        return ""
    style = (style or "bold").lower()
    if style in STYLES:
        m = STYLES[style]
        return "".join(m.get(ch, ch) for ch in text)
    if style in COMBINING:
        c = COMBINING[style]
        return "".join(ch + c if not ch.isspace() else ch for ch in text)
    if style == "fullwidth":
        return _fullwidth(text)
    if style == "small_caps":
        return _smallcaps(text)
    if style == "circle":
        return _circle(text)
    raise ValueError(f"Unknown style: {style}")


_font_cache: Dict[int, str] = {}


def get_font_style(bot_id: int) -> str:
    if bot_id in _font_cache:
        return _font_cache[bot_id]
    with SessionLocal() as s:
        b = s.get(BotRow, bot_id)
        style = (b.font_style if b and b.font_style else "bold")
    _font_cache[bot_id] = style
    return style


def set_font_style_cache(bot_id: int, style: str):
    _font_cache[bot_id] = style


def styled(text: str, bot_id: int) -> str:
    """Apply bot's default font style to plain text."""
    try:
        return transform(text, get_font_style(bot_id))
    except Exception:
        return text

# ============================================================
# DB HELPERS
# ============================================================
def get_bot(bot_id: int) -> Optional[BotRow]:
    with SessionLocal() as s:
        return s.get(BotRow, bot_id)


def get_group(bot_id: int, chat_id: int) -> Optional[GroupSetting]:
    with SessionLocal() as s:
        return s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()


def ensure_group(bot_id: int, chat_id: int, chat_title: str = None) -> GroupSetting:
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        if not g:
            g = GroupSetting(bot_id=bot_id, chat_id=chat_id, chat_title=chat_title)
            s.add(g)
            s.commit()
            s.refresh(g)
        elif chat_title and g.chat_title != chat_title:
            g.chat_title = chat_title
            s.commit()
        return g


def _eff_welcome(bot_id: int, chat_id: int) -> Optional[str]:
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        b = s.get(BotRow, bot_id)
    if g and g.welcome_message:
        return g.welcome_message
    return b.welcome_message if b else None


def _eff_goodbye(bot_id: int, chat_id: int) -> Optional[str]:
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        b = s.get(BotRow, bot_id)
    if g and g.goodbye_message:
        return g.goodbye_message
    return b.goodbye_message if b else None


def _eff_rules(bot_id: int, chat_id: int) -> Optional[str]:
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        b = s.get(BotRow, bot_id)
    if g and g.rules_text:
        return g.rules_text
    return b.rules_text if b else None

# ============================================================
# BOT MANAGER
# ============================================================
class BotManager:
    def __init__(self):
        self.workers: Dict[int, asyncio.Task] = {}
        self.bots: Dict[int, Bot] = {}
        self._lock = asyncio.Lock()
        self.started_at = time.time()

    def status(self, bot_id: int) -> str:
        t = self.workers.get(bot_id)
        if not t:
            return "stopped"
        if t.done():
            if t.cancelled():
                return "stopped"
            try:
                t.result()
                return "stopped"
            except Exception:
                return "error"
        return "running"

    def count_running(self) -> int:
        return sum(1 for t in self.workers.values() if not t.done())

    def count_errors(self) -> int:
        n = 0
        for t in self.workers.values():
            if t.done() and not t.cancelled():
                try:
                    t.result()
                except Exception:
                    n += 1
        return n

    async def start(self, bot_id: int, token: str):
        async with self._lock:
            if bot_id in self.workers and not self.workers[bot_id].done():
                log.info(f"Bot {bot_id} already running, skipping")
                return
            bot = Bot(token=token, default=DefaultBotProperties(parse_mode="HTML"))
            dp = Dispatcher()
            register_handlers(dp, bot_id)
            self.bots[bot_id] = bot
            task = asyncio.create_task(self._run(bot, dp), name=f"bot-{bot_id}")
            self.workers[bot_id] = task
            log.info(f"✅ Bot {bot_id} started")

    async def _run(self, bot: Bot, dp: Dispatcher):
        try:
            await bot.delete_webhook(drop_pending_updates=False)
            await dp.start_polling(bot, handle_signals=False)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception(f"Bot worker crashed: {e}")
            raise

    async def stop(self, bot_id: int):
        async with self._lock:
            task = self.workers.pop(bot_id, None)
            bot = self.bots.pop(bot_id, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        if bot:
            try:
                await bot.session.close()
            except Exception:
                pass
        log.info(f"Bot {bot_id} stopped")

    async def restart(self, bot_id: int):
        await self.stop(bot_id)
        b = get_bot(bot_id)
        if not b:
            return
        await self.start(bot_id, decrypt(b.token_encrypted.encode()))

    async def recover(self):
        with SessionLocal() as s:
            rows = [(b.id, decrypt(b.token_encrypted.encode()))
                    for b in s.query(BotRow).all()]
        for bot_id, token in rows:
            try:
                await self.start(bot_id, token)
            except Exception as e:
                log.exception(f"Recovery failed for bot {bot_id}: {e}")

    async def shutdown_all(self):
        for bid in list(self.workers.keys()):
            await self.stop(bid)


manager = BotManager()

# ============================================================
# TELEGRAM HELPERS
# ============================================================
URL_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/)", re.I)


def has_link(text: str) -> bool:
    return bool(URL_RE.search(text or ""))


async def is_admin(msg: Message, bot: Bot) -> bool:
    if msg.chat.type == "private":
        return True
    if not msg.from_user:
        return False
    try:
        m = await bot.get_chat_member(msg.chat.id, msg.from_user.id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception:
        return False


def get_target(msg: Message, command: CommandObject) -> Tuple[Optional[int], Optional[str]]:
    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
        return u.id, u.first_name
    if command.args:
        parts = command.args.split(maxsplit=1)
        try:
            uid = int(parts[0])
            return uid, str(uid)
        except ValueError:
            return None, None
    return None, None


async def send_styled(msg: Message, bot_id: int, text: str, **kw):
    """Send text with bot's default font style applied (plain text)."""
    return await msg.answer(styled(text, bot_id), **kw)


_flood: Dict[Tuple[int, int, int], List[float]] = {}


def _check_flood(bot_id: int, chat_id: int, user_id: int) -> bool:
    key = (bot_id, chat_id, user_id)
    now = time.time()
    g = get_group(bot_id, chat_id)
    if not g or not g.antiflood_enabled:
        return False
    limit = g.antiflood_limit or 10
    window = g.antiflood_window or 10
    times = [t for t in _flood.get(key, []) if now - t < window]
    times.append(now)
    _flood[key] = times
    return len(times) > limit


async def _ai_reply(bot_id: int, chat_id: int, text: str, user_name: str) -> Optional[str]:
    with SessionLocal() as s:
        b = s.get(BotRow, bot_id)
        if not b or not b.ai_enabled or not b.ai_api_key_encrypted:
            return None
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        if g and not g.ai_enabled:
            return None
        url = b.ai_base_url or "https://api.openai.com/v1/chat/completions"
        model = b.ai_model or "gpt-4o-mini"
        key = decrypt(b.ai_api_key_encrypted.encode())
        system = b.ai_system_prompt or (
            "You are HaRo Guard, a helpful Telegram group assistant. "
            "Reply briefly. Use English or Hinglish depending on the user."
        )
        max_tokens = b.ai_max_tokens or 256
        temp = float(b.ai_temperature or 0.7)

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": f"{user_name} says: {text}"},
                    ],
                    "max_tokens": max_tokens,
                    "temperature": temp,
                },
            )
            if r.status_code != 200:
                log.warning(f"AI {r.status_code}: {r.text[:200]}")
                return None
            data = r.json()
            return data["choices"][0]["message"]["content"].strip()[:4000]
    except Exception as e:
        log.warning(f"AI error: {e}")
        return None

# ============================================================
# TELEGRAM HANDLERS
# ============================================================
def register_handlers(dp: Dispatcher, bot_id: int):
    r = Router(name=f"bot-{bot_id}")

    # ---------- NEW MEMBER (Welcome) ----------
    @r.message(F.new_chat_members)
    async def on_new_member(msg: Message, bot: Bot):
        try:
            ensure_group(bot_id, msg.chat.id, msg.chat.title)
        except Exception:
            pass
        for member in msg.new_chat_members:
            if member.is_bot or member.id == bot.id:
                continue
            tmpl = _eff_welcome(bot_id, msg.chat.id)
            if not tmpl:
                continue
            try:
                text = tmpl.format(
                    name=member.first_name or "friend",
                    username=f"@{member.username}" if member.username else member.first_name or "friend",
                    chat=msg.chat.title or "this group",
                    id=member.id,
                )
            except Exception:
                text = tmpl
            await send_styled(msg, bot_id, text)

    # ---------- MEMBER LEFT (Goodbye) ----------
    @r.message(F.left_chat_member)
    async def on_member_left(msg: Message, bot: Bot):
        m = msg.left_chat_member
        if not m or m.is_bot:
            return
        tmpl = _eff_goodbye(bot_id, msg.chat.id)
        if not tmpl:
            return
        try:
            text = tmpl.format(
                name=m.first_name or "friend",
                username=f"@{m.username}" if m.username else m.first_name or "friend",
                chat=msg.chat.title or "this group",
                id=m.id,
            )
        except Exception:
            text = tmpl
        await send_styled(msg, bot_id, text)

    # ---------- START ----------
    @r.message(Command("start"))
    async def cmd_start(msg: Message):
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Help", callback_data="u:help"),
             InlineKeyboardButton(text="Rules", callback_data="u:rules")],
            [InlineKeyboardButton(text="Fonts", callback_data="u:fonts"),
             InlineKeyboardButton(text="About", callback_data="u:about")],
        ])
        await msg.answer(
            "👋 <b>Welcome to HaRo Guard!</b>\n\n"
            "Your smart Telegram group assistant.\n\n"
            "Add me to a group and give admin rights to unlock full power.",
            reply_markup=kb,
        )

    @r.callback_query(F.data.startswith("u:"))
    async def on_user_cb(cb: CallbackQuery):
        await cb.answer()
        what = cb.data.split(":", 1)[1]
        if what == "help":
            await cb.message.answer(
                "<b>Commands</b>\n"
                "/fonts — list font styles\n"
                "/font &lt;style&gt; &lt;text&gt; — apply font\n"
                "/rules — show group rules\n"
                "/id — your ID\n"
                "/info — your info\n"
                "/notes — group notes\n"
            )
        elif what == "rules":
            txt = _eff_rules(bot_id, cb.message.chat.id) if cb.message.chat.type != "private" else None
            await cb.message.answer(styled(txt or "No rules set for this chat yet.", bot_id))
        elif what == "fonts":
            await cb.message.answer("Available: " + ", ".join(AVAILABLE_STYLES))
        elif what == "about":
            await cb.message.answer(
                "<b>HaRo Guard</b>\nSmart group manager.\n"
                "Powered by Aiogram 3 + FastAPI."
            )

    # ---------- HELP ----------
    @r.message(Command("help"))
    async def cmd_help(msg: Message, bot: Bot):
        admin = await is_admin(msg, bot)
        text = (
            "<b>👤 User Commands</b>\n"
            "/start — main menu\n"
            "/help — this message\n"
            "/fonts — list font styles\n"
            "/font &lt;style&gt; &lt;text&gt; — transform text\n"
            "/rules — show rules\n"
            "/id — your ID\n"
            "/info — your info\n"
            "/notes — list notes\n"
            "/get &lt;name&gt; — fetch a note\n"
            "/warnings — your warnings\n"
        )
        if admin:
            text += (
                "\n<b>🛡 Admin Commands</b>\n"
                "/setwelcome &lt;text&gt; — set welcome (placeholders: {name} {username} {chat} {id})\n"
                "/setgoodbye &lt;text&gt; — set goodbye\n"
                "/setrules &lt;text&gt; — set rules\n"
                "/addfilter &lt;word&gt; &lt;reply&gt;\n"
                "/delfilter &lt;word&gt;\n"
                "/filters — list filters\n"
                "/savenote &lt;name&gt; &lt;content&gt;\n"
                "/delnote &lt;name&gt;\n"
                "/warn (reply/id) [reason]\n"
                "/warnings (reply/id)\n"
                "/resetwarn (reply/id)\n"
                "/ban /unban /kick /mute /unmute\n"
                "/purge &lt;n&gt; — delete last n messages\n"
                "/pin /unpin\n"
                "/antiflood on|off [limit] [window]\n"
                "/antilink on|off\n"
                "/ai on|off\n"
                "/admins — list admins\n"
            )
        await msg.answer(text)

    # ---------- FONTS ----------
    @r.message(Command("fonts"))
    async def cmd_fonts(msg: Message):
        await msg.answer("Available styles:\n" + ", ".join(AVAILABLE_STYLES))

    @r.message(Command("font"))
    async def cmd_font(msg: Message, command: CommandObject):
        args = (command.args or "").split(maxsplit=1)
        if len(args) < 2:
            await msg.answer("Usage: <code>/font &lt;style&gt; &lt;text&gt;</code>\nExample: <code>/font bold Hello</code>")
            return
        style, text = args[0].lower(), args[1]
        try:
            await msg.answer(transform(text, style))
        except ValueError as e:
            await msg.answer(f"❌ {e}")

    @r.message(Command("fontstyle"))
    async def cmd_fontstyle(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type != "private" and not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        if not command.args:
            await msg.answer(f"Current default style: <b>{get_font_style(bot_id)}</b>")
            return
        style = command.args.strip().lower()
        if style not in AVAILABLE_STYLES:
            await msg.answer(f"❌ Unknown. Available: {', '.join(AVAILABLE_STYLES)}")
            return
        set_font_style_cache(bot_id, style)
        with SessionLocal() as s:
            b = s.get(BotRow, bot_id)
            if b:
                b.font_style = style
                s.commit()
        await msg.answer(f"✅ Default style set to <b>{style}</b>")

    # ---------- ID / INFO ----------
    @r.message(Command("id"))
    async def cmd_id(msg: Message):
        await msg.answer(
            f"Chat ID: <code>{msg.chat.id}</code>\n"
            f"Your ID: <code>{msg.from_user.id}</code>"
        )

    @r.message(Command("info"))
    async def cmd_info(msg: Message):
        u = msg.from_user
        await msg.answer(
            f"<b>Your info</b>\n"
            f"Name: {u.first_name or '-'}\n"
            f"Username: @{u.username or '-'}\n"
            f"ID: <code>{u.id}</code>\n"
            f"Language: {u.language_code or 'en'}"
        )

    # ---------- RULES ----------
    @r.message(Command("rules"))
    async def cmd_rules(msg: Message):
        if msg.chat.type == "private":
            await msg.answer("Rules are only available in groups.")
            return
        txt = _eff_rules(bot_id, msg.chat.id)
        await send_styled(msg, bot_id, txt or "No rules set for this group yet.")

    @r.message(Command("setrules"))
    async def cmd_setrules(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only (use in group).")
            return
        if not command.args:
            await msg.answer("Usage: <code>/setrules &lt;text&gt;</code>")
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.rules_text = command.args
            s.commit()
        await msg.answer("✅ Rules updated for this group.")

    # ---------- WELCOME / GOODBYE ----------
    @r.message(Command("setwelcome"))
    async def cmd_setwelcome(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only (use in group).")
            return
        if not command.args:
            await msg.answer(
                "Usage: <code>/setwelcome Welcome {name} to {chat}!</code>\n"
                "Placeholders: {name} {username} {chat} {id}\n"
                "Send <code>/setwelcome clear</code> to reset."
            )
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.welcome_message = None if command.args.lower() == "clear" else command.args
            s.commit()
        await msg.answer("✅ Welcome updated.")

    @r.message(Command("setgoodbye"))
    async def cmd_setgoodbye(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only (use in group).")
            return
        if not command.args:
            await msg.answer("Usage: <code>/setgoodbye Goodbye {name}!</code> (or <code>clear</code>)")
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.goodbye_message = None if command.args.lower() == "clear" else command.args
            s.commit()
        await msg.answer("✅ Goodbye updated.")

    # ---------- FILTERS ----------
    @r.message(Command("addfilter"))
    async def cmd_addfilter(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only (use in group).")
            return
        args = (command.args or "").split(maxsplit=1)
        if len(args) < 2:
            await msg.answer("Usage: <code>/addfilter &lt;keyword&gt; &lt;reply text&gt;</code>")
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            existing = s.query(Filter).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, keyword=args[0].lower()
            ).first()
            if existing:
                existing.response = args[1]
            else:
                s.add(Filter(bot_id=bot_id, chat_id=msg.chat.id,
                             keyword=args[0].lower(), response=args[1]))
            s.commit()
        await msg.answer(f"✅ Filter <code>{args[0]}</code> saved.")

    @r.message(Command("delfilter"))
    async def cmd_delfilter(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        if not command.args:
            await msg.answer("Usage: <code>/delfilter &lt;keyword&gt;</code>")
            return
        with SessionLocal() as s:
            f = s.query(Filter).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, keyword=command.args.strip().lower()
            ).first()
            if f:
                s.delete(f)
                s.commit()
                await msg.answer(f"✅ Removed filter <code>{command.args}</code>.")
            else:
                await msg.answer("❌ Filter not found.")

    @r.message(Command("filters"))
    async def cmd_filters(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        with SessionLocal() as s:
            fs = s.query(Filter).filter_by(bot_id=bot_id, chat_id=msg.chat.id).all()
        if not fs:
            await msg.answer("No filters set.")
            return
        lines = [f"• <code>{f.keyword}</code> → {f.response[:60]}" for f in fs]
        await msg.answer("<b>Filters</b>\n" + "\n".join(lines))

    # ---------- NOTES ----------
    @r.message(Command("savenote"))
    async def cmd_savenote(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        args = (command.args or "").split(maxsplit=1)
        if len(args) < 2:
            await msg.answer("Usage: <code>/savenote &lt;name&gt; &lt;content&gt;</code>")
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            existing = s.query(Note).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, name=args[0].lower()
            ).first()
            if existing:
                existing.content = args[1]
            else:
                s.add(Note(bot_id=bot_id, chat_id=msg.chat.id,
                           name=args[0].lower(), content=args[1]))
            s.commit()
        await msg.answer(f"✅ Note <code>{args[0]}</code> saved.")

    @r.message(Command("delnote"))
    async def cmd_delnote(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        if not command.args:
            await msg.answer("Usage: <code>/delnote &lt;name&gt;</code>")
            return
        with SessionLocal() as s:
            n = s.query(Note).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, name=command.args.strip().lower()
            ).first()
            if n:
                s.delete(n)
                s.commit()
                await msg.answer(f"✅ Removed note <code>{command.args}</code>.")
            else:
                await msg.answer("❌ Note not found.")

    @r.message(Command("notes"))
    async def cmd_notes(msg: Message):
        if msg.chat.type == "private":
            await msg.answer("Notes are group-only.")
            return
        with SessionLocal() as s:
            ns = s.query(Note).filter_by(bot_id=bot_id, chat_id=msg.chat.id).all()
        if not ns:
            await msg.answer("No notes saved.")
            return
        await msg.answer("<b>Notes</b>\n" + "\n".join(f"• <code>{n.name}</code>" for n in ns))

    @r.message(Command("get"))
    async def cmd_get(msg: Message, command: CommandObject):
        if msg.chat.type == "private":
            await msg.answer("Group-only.")
            return
        if not command.args:
            await msg.answer("Usage: <code>/get &lt;name&gt;</code>")
            return
        with SessionLocal() as s:
            n = s.query(Note).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, name=command.args.strip().lower()
            ).first()
        if not n:
            await msg.answer("❌ Note not found.")
            return
        await send_styled(msg, bot_id, n.content)

    # ---------- WARNINGS ----------
    @r.message(Command("warn"))
    async def cmd_warn(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        target_id, target_name = get_target(msg, command)
        if not target_id:
            await msg.answer("Usage: reply to a user or <code>/warn &lt;user_id&gt; [reason]</code>")
            return
        reason = command.args or "no reason"
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            s.add(Warning(bot_id=bot_id, chat_id=msg.chat.id,
                          user_id=target_id, username=target_name, reason=reason))
            s.commit()
            count = s.query(func.count(Warning.id)).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, user_id=target_id
            ).scalar()
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            limit = g.warn_limit if g else 3
        await msg.answer(
            f"⚠️ <b>{target_name}</b> warned ({count}/{limit}). Reason: {reason}"
        )
        if count >= limit:
            try:
                await bot.ban_chat_member(msg.chat.id, target_id)
                await msg.answer(f"🚫 <b>{target_name}</b> reached max warnings — banned.")
                with SessionLocal() as s:
                    s.query(Warning).filter_by(
                        bot_id=bot_id, chat_id=msg.chat.id, user_id=target_id
                    ).delete()
                    s.commit()
            except Exception as e:
                await msg.answer(f"⚠️ Auto-ban failed: {e}")

    @r.message(Command("warnings"))
    async def cmd_warnings(msg: Message, command: CommandObject):
        if msg.chat.type == "private":
            await msg.answer("Group-only.")
            return
        target_id, target_name = get_target(msg, command)
        if not target_id:
            target_id = msg.from_user.id
            target_name = msg.from_user.first_name or str(target_id)
        with SessionLocal() as s:
            ws = s.query(Warning).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, user_id=target_id
            ).all()
        if not ws:
            await msg.answer(f"✅ <b>{target_name}</b> has no warnings.")
            return
        lines = [f"{i+1}. {w.reason or 'no reason'}" for i, w in enumerate(ws)]
        await msg.answer(f"⚠️ <b>{target_name}</b> warnings ({len(ws)}):\n" + "\n".join(lines))

    @r.message(Command("resetwarn"))
    async def cmd_resetwarn(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            await msg.answer("🚫 Admin only.")
            return
        target_id, target_name = get_target(msg, command)
        if not target_id:
            await msg.answer("Reply to a user or <code>/resetwarn &lt;user_id&gt;</code>")
            return
        with SessionLocal() as s:
            s.query(Warning).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, user_id=target_id
            ).delete()
            s.commit()
        await msg.answer(f"✅ Warnings reset for <b>{target_name}</b>.")

    # ---------- MODERATION ----------
    @r.message(Command("ban"))
    async def cmd_ban(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        uid, name = get_target(msg, command)
        if not uid:
            await msg.answer("Reply to a user or <code>/ban &lt;user_id&gt;</code>")
            return
        try:
            await bot.ban_chat_member(msg.chat.id, uid)
            await msg.answer(f"🚫 <b>{name}</b> banned.")
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("unban"))
    async def cmd_unban(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        if not command.args:
            await msg.answer("Usage: <code>/unban &lt;user_id&gt;</code>")
            return
        try:
            uid = int(command.args.split()[0])
            await bot.unban_chat_member(msg.chat.id, uid)
            await msg.answer(f"✅ User <code>{uid}</code> unbanned.")
        except ValueError:
            await msg.answer("❌ Invalid user ID.")
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("kick"))
    async def cmd_kick(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        uid, name = get_target(msg, command)
        if not uid:
            await msg.answer("Reply to a user or <code>/kick &lt;user_id&gt;</code>")
            return
        try:
            await bot.ban_chat_member(msg.chat.id, uid)
            await bot.unban_chat_member(msg.chat.id, uid)
            await msg.answer(f"👢 <b>{name}</b> kicked.")
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("mute"))
    async def cmd_mute(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        uid, name = get_target(msg, command)
        if not uid:
            await msg.answer("Reply or <code>/mute &lt;user_id&gt;</code>")
            return
        try:
            await bot.restrict_chat_member(
                msg.chat.id, uid,
                permissions={"can_send_messages": False}
            )
            await msg.answer(f"🔇 <b>{name}</b> muted.")
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("unmute"))
    async def cmd_unmute(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        uid, name = get_target(msg, command)
        if not uid:
            await msg.answer("Reply or <code>/unmute &lt;user_id&gt;</code>")
            return
        try:
            from aiogram.types import ChatPermissions
            await bot.restrict_chat_member(
                msg.chat.id, uid,
                permissions=ChatPermissions(
                    can_send_messages=True,
                    can_send_media_messages=True,
                    can_send_other_messages=True,
                    can_add_web_page_previews=True,
                )
            )
            await msg.answer(f"🔊 <b>{name}</b> unmuted.")
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("purge"))
    async def cmd_purge(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        try:
            n = int(command.args or "10")
        except ValueError:
            await msg.answer("Usage: <code>/purge &lt;count&gt;</code>")
            return
        n = min(max(n, 1), 100)
        deleted = 0
        for i in range(1, n + 1):
            try:
                await bot.delete_message(msg.chat.id, msg.message_id - i)
                deleted += 1
            except Exception:
                pass
        try:
            await msg.delete()
        except Exception:
            pass
        report = await msg.answer(f"🧹 Deleted {deleted} messages.")
        await asyncio.sleep(3)
        try:
            await report.delete()
        except Exception:
            pass

    @r.message(Command("pin"))
    async def cmd_pin(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        if msg.reply_to_message:
            try:
                await bot.pin_chat_message(msg.chat.id, msg.reply_to_message.message_id)
                await msg.answer("📌 Pinned.")
            except Exception as e:
                await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("unpin"))
    async def cmd_unpin(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        try:
            await bot.unpin_chat_message(msg.chat.id)
            await msg.answer("📌 Unpinned.")
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    @r.message(Command("admins"))
    async def cmd_admins(msg: Message, bot: Bot):
        if msg.chat.type == "private":
            await msg.answer("Group-only.")
            return
        try:
            admins = await bot.get_chat_administrators(msg.chat.id)
            lines = []
            for a in admins:
                u = a.user
                role = "👑" if a.status == ChatMemberStatus.CREATOR else "🛡"
                lines.append(f"{role} {u.first_name or '-'} @{u.username or '-'} (<code>{u.id}</code>)")
            await msg.answer("<b>Admins</b>\n" + "\n".join(lines))
        except Exception as e:
            await msg.answer(f"❌ Failed: {e}")

    # ---------- PROTECTION TOGGLES ----------
    @r.message(Command("antiflood"))
    async def cmd_antiflood(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        args = (command.args or "").split()
        if not args:
            await msg.answer("Usage: <code>/antiflood on|off [limit] [window]</code>")
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.antiflood_enabled = args[0].lower() == "on"
            if len(args) >= 2:
                try: g.antiflood_limit = int(args[1])
                except ValueError: pass
            if len(args) >= 3:
                try: g.antiflood_window = int(args[2])
                except ValueError: pass
            s.commit()
        await msg.answer(f"✅ Anti-flood {'ON' if args[0].lower()=='on' else 'OFF'}.")

    @r.message(Command("antilink"))
    async def cmd_antilink(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return
        args = (command.args or "").split()
        if not args or args[0].lower() not in ("on", "off"):
            await msg.answer("Usage: <code>/antilink on|off</code>")
            return
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.antilink_enabled = args[0].lower() == "on"
            s.commit()
        await msg.answer(f"✅ Anti-link {'ON' if args[0].lower()=='on' else 'OFF'}.")

    @r.message(Command("ai"))
    async def cmd_ai(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private":
            await msg.answer("Group-only.")
            return
        args = (command.args or "").split(maxsplit=1)
        if not args:
            await msg.answer("Usage: <code>/ai on|off</code> or <code>/ai &lt;question&gt;</code>")
            return
        if args[0].lower() in ("on", "off"):
            if not await is_admin(msg, bot):
                await msg.answer("🚫 Admin only.")
                return
            ensure_group(bot_id, msg.chat.id, msg.chat.title)
            with SessionLocal() as s:
                g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
                g.ai_enabled = args[0].lower() == "on"
                s.commit()
            await msg.answer(f"✅ AI auto-reply {'ON' if args[0].lower()=='on' else 'OFF'}.")
            return
        # one-shot question
        reply = await _ai_reply(bot_id, msg.chat.id, command.args, msg.from_user.first_name or "user")
        if reply:
            await msg.reply(reply)
        else:
            await msg.answer("❌ AI not available (check bot config on website).")

    # ---------- MESSAGE CATCHER ----------
    @r.message(F.text)
    async def on_text(msg: Message, bot: Bot):
        # Skip commands
        if msg.text.startswith("/"):
            return
        # Skip bot messages
        if msg.from_user and msg.from_user.is_bot:
            return
        # Skip admins for protection checks
        admin = await is_admin(msg, bot)

        if not admin:
            # Anti-flood
            if _check_flood(bot_id, msg.chat.id, msg.from_user.id):
                try:
                    await bot.restrict_chat_member(
                        msg.chat.id, msg.from_user.id,
                        permissions={"can_send_messages": False}
                    )
                    await msg.answer("🚫 Flood detected — muted for a while.")
                except Exception:
                    pass
                return

            # Anti-link
            g = get_group(bot_id, msg.chat.id)
            if g and g.antilink_enabled and has_link(msg.text):
                try:
                    await msg.delete()
                    await msg.answer(f"🚫 Links not allowed, {msg.from_user.first_name or 'user'}.")
                except Exception:
                    pass
                return

        # Filters (respond if keyword matches)
        with SessionLocal() as s:
            fs = s.query(Filter).filter_by(bot_id=bot_id, chat_id=msg.chat.id).all()
        lower = msg.text.lower()
        for f in fs:
            if f.keyword in lower:
                await send_styled(msg, bot_id, f.response)
                return

        # AI auto-reply (only if enabled + mentioned or reply-to-bot)
        try:
            me = await bot.get_me()
            mentioned = f"@{me.username}" in msg.text
            is_reply = msg.reply_to_message and msg.reply_to_message.from_user and \
                       msg.reply_to_message.from_user.id == me.id
            if mentioned or is_reply:
                clean = msg.text.replace(f"@{me.username}", "").strip()
                if clean:
                    reply = await _ai_reply(bot_id, msg.chat.id, clean,
                                            msg.from_user.first_name or "user")
                    if reply:
                        await msg.reply(reply)
        except Exception as e:
            log.debug(f"AI check error: {e}")

    dp.include_router(r)

# ============================================================
# AUTH
# ============================================================
serializer = URLSafeTimedSerializer(SESSION_SECRET, salt="haro-session")


def make_session() -> str:
    return serializer.dumps({"u": "owner", "t": int(time.time())})


def verify_session(token: Optional[str]) -> bool:
    if not token:
        return False
    try:
        data = serializer.loads(token, max_age=SESSION_MAX_AGE)
        return data.get("u") == "owner"
    except Exception:
        return False


def require_owner(request: Request):
    if not verify_session(request.cookies.get("haro_session")):
        raise HTTPException(401, "Not authenticated")


_login_attempts: Dict[str, List[float]] = {}


def rate_limit_ok(ip: str) -> bool:
    now = time.time()
    hits = [t for t in _login_attempts.get(ip, []) if now - t < 300]
    _login_attempts[ip] = hits
    return len(hits) < 10

# ============================================================
# FASTAPI
# ============================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("🚀 Startup — recovering bots")
    await manager.recover()
    yield
    log.info("🛑 Shutdown")
    await manager.shutdown_all()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(BASE / "templates"))

# ---------- Pages ----------
@app.get("/", response_class=HTMLResponse)
async def login_page(request: Request):
    if verify_session(request.cookies.get("haro_session")):
        return RedirectResponse("/dashboard")
    return templates.TemplateResponse("login.html", {"request": request})


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    if not verify_session(request.cookies.get("haro_session")):
        return RedirectResponse("/")
    return templates.TemplateResponse("dashboard.html", {"request": request})


# ---------- Auth ----------
@app.post("/api/login")
async def api_login(request: Request, payload: dict):
    ip = request.client.host if request.client else "unknown"
    if not rate_limit_ok(ip):
        raise HTTPException(429, "Too many attempts")
    pwd = payload.get("password", "")
    if not verify_password(pwd):
        _login_attempts.setdefault(ip, []).append(time.time())
        raise HTTPException(401, "Invalid password")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(
        "haro_session", make_session(),
        httponly=True, secure=COOKIE_SECURE,
        samesite="lax", max_age=SESSION_MAX_AGE, path="/",
    )
    return resp


@app.post("/api/logout")
async def api_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("haro_session")
    return resp


# ---------- Bots ----------
@app.get("/api/bots")
async def api_list_bots(_=Depends(require_owner)):
    with SessionLocal() as s:
        rows = s.query(BotRow).all()
        return [{
            "id": b.id, "name": b.name, "username": b.username,
            "telegram_id": b.telegram_id,
            "status": manager.status(b.id),
            "font_style": b.font_style or "bold",
            "welcome_message": b.welcome_message or "",
            "goodbye_message": b.goodbye_message or "",
            "rules_text": b.rules_text or "",
            "ai_enabled": bool(b.ai_enabled),
            "ai_provider": b.ai_provider or "",
            "ai_base_url": b.ai_base_url or "",
            "ai_has_key": bool(b.ai_api_key_encrypted),
            "ai_model": b.ai_model or "",
            "ai_system_prompt": b.ai_system_prompt or "",
            "ai_temperature": b.ai_temperature or "0.7",
            "ai_max_tokens": b.ai_max_tokens or 256,
        } for b in rows]


@app.post("/api/bots")
async def api_add_bot(payload: dict, _=Depends(require_owner)):
    name = (payload.get("name") or "").strip() or None
    token = (payload.get("token") or "").strip()
    if not token:
        raise HTTPException(400, "Token required")

    bot = Bot(token=token)
    try:
        me = await bot.get_me()
    except Exception as e:
        raise HTTPException(400, f"Invalid token: {e}")
    finally:
        try:
            await bot.session.close()
        except Exception:
            pass

    with SessionLocal() as s:
        if s.query(BotRow).filter_by(telegram_id=me.id).first():
            raise HTTPException(409, "Bot already registered")
        b = BotRow(
            name=name or me.first_name,
            username=me.username,
            telegram_id=me.id,
            token_encrypted=encrypt(token).decode(),
            font_style="bold",
        )
        s.add(b); s.commit(); s.refresh(b)
        bot_id = b.id

    await manager.start(bot_id, token)
    return {"id": bot_id, "username": me.username, "telegram_id": me.id, "status": "running"}


@app.post("/api/bots/{bot_id}/restart")
async def api_restart_bot(bot_id: int, _=Depends(require_owner)):
    if not get_bot(bot_id):
        raise HTTPException(404, "Bot not found")
    await manager.restart(bot_id)
    return {"ok": True}


@app.post("/api/bots/{bot_id}/stop")
async def api_stop_bot(bot_id: int, _=Depends(require_owner)):
    await manager.stop(bot_id)
    return {"ok": True}


@app.post("/api/bots/{bot_id}/remove")
async def api_remove_bot(bot_id: int, _=Depends(require_owner)):
    await manager.stop(bot_id)
    _font_cache.pop(bot_id, None)
    with SessionLocal() as s:
        b = s.get(BotRow, bot_id)
        if b:
            s.delete(b)
            # also clean related data
            for model in (GroupSetting, Filter, Note, Warning, BlacklistWord):
                s.query(model).filter_by(bot_id=bot_id).delete()
            s.commit()
    return {"ok": True}


@app.patch("/api/bots/{bot_id}/config")
async def api_update_config(bot_id: int, payload: dict, _=Depends(require_owner)):
    with SessionLocal() as s:
        b = s.get(BotRow, bot_id)
        if not b:
            raise HTTPException(404, "Bot not found")

        if "font_style" in payload:
            if payload["font_style"] not in AVAILABLE_STYLES:
                raise HTTPException(400, "Invalid font style")
            b.font_style = payload["font_style"]
            set_font_style_cache(bot_id, payload["font_style"])

        for key in ("welcome_message", "goodbye_message", "rules_text",
                    "ai_provider", "ai_base_url", "ai_model", "ai_system_prompt"):
            if key in payload:
                v = payload[key]
                setattr(b, key, (v or None))

        if "ai_enabled" in payload:
            b.ai_enabled = bool(payload["ai_enabled"])

        if "ai_api_key" in payload:
            v = payload["ai_api_key"]
            if v:
                b.ai_api_key_encrypted = encrypt(v).decode()
            elif payload.get("ai_api_key_clear"):
                b.ai_api_key_encrypted = None

        if "ai_temperature" in payload:
            try: b.ai_temperature = str(float(payload["ai_temperature"]))
            except (ValueError, TypeError): pass
        if "ai_max_tokens" in payload:
            try: b.ai_max_tokens = int(payload["ai_max_tokens"])
            except (ValueError, TypeError): pass

        s.commit()
    return {"ok": True}


@app.get("/api/styles")
async def api_styles(_=Depends(require_owner)):
    return {"styles": AVAILABLE_STYLES}


@app.get("/api/stats")
async def api_stats(_=Depends(require_owner)):
    with SessionLocal() as s:
        total = s.query(func.count(BotRow.id)).scalar()
    return {
        "total_bots": total,
        "running": manager.count_running(),
        "errors": manager.count_errors(),
        "uptime": f"{int(time.time() - manager.started_at)}s",
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
