"""
HaRo Guard — main.py (A to Z Complete)

• Gemini AI active by default (AQ. + AIza keys supported)
• Replies logically to EVERY message (with context memory + cooldown)
• /commands -> full list + current time
• /adduser, /deluser, /users -> owner user management
• /unban, /unbanall, /banlist -> FULL UNBAN SYSTEM ACTIVE
• All moderation, filters, notes, warnings, antiflood, antilink active
• Locked premium font style (auto-applied, cannot be changed from TG)
• Random premium emojis on every bot reply
"""

import os, sys, asyncio, logging, time, re, random, hmac as _hmac
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone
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
    BigInteger, func, text as sql_text,
)
from sqlalchemy.orm import declarative_base, sessionmaker

from aiogram import Bot, Dispatcher, Router, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ChatPermissions,
)
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus

# ============================================================
# LOGGING
# ============================================================
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
)
log = logging.getLogger("haro")
BASE = Path(__file__).parent

# ============================================================
# ENV
# ============================================================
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
    sys.exit("❌ Set OWNER_PASSWORD or OWNER_PASSWORD_HASH")

SESSION_SECRET = _require("SESSION_SECRET")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE / 'haro.db'}")
SESSION_MAX_AGE = int(os.getenv("SESSION_MAX_AGE", "86400"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"

# Optional strict owner Telegram ID (0 = first /adduser becomes owner)
try:
    OWNER_TELEGRAM_ID = int(os.getenv("OWNER_TELEGRAM_ID", "0") or "0")
except ValueError:
    OWNER_TELEGRAM_ID = 0

# ============================================================
# GEMINI API KEYS (default hardcoded so it works immediately)
# ============================================================
GEMINI_API_KEYS_FALLBACK = [
    k.strip() for k in [
        os.getenv("GEMINI_API_KEY", ""),
        "AQ.Ab8RN6L1dLA-l8_L14aFy_dY-W5dE5tXYn30DlacEiV7WHXoLg",
    ] if k and k.strip()
]

GEMINI_MODEL_DEFAULT = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# ============================================================
# DATABASE
# ============================================================
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, echo=False, future=True, connect_args=connect_args)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()


class BotRow(Base):
    __tablename__ = "bots"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255))
    username = Column(String(255))
    telegram_id = Column(BigInteger, unique=True, nullable=False)
    token_encrypted = Column(Text, nullable=False)

    font_style = Column(String(50), default="bold_script")
    welcome_message = Column(Text, nullable=True)
    goodbye_message = Column(Text, nullable=True)
    rules_text = Column(Text, nullable=True)

    ai_enabled = Column(Boolean, default=True)
    ai_provider = Column(String(100), default="gemini")
    ai_base_url = Column(String(500), nullable=True)
    ai_api_key_encrypted = Column(Text, nullable=True)
    ai_model = Column(String(200), default="gemini-2.0-flash")
    ai_system_prompt = Column(Text, nullable=True)
    ai_temperature = Column(String(20), default="0.9")
    ai_max_tokens = Column(Integer, default=300)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class GroupSetting(Base):
    __tablename__ = "group_settings"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    chat_title = Column(String(500), nullable=True)

    welcome_message = Column(Text, nullable=True)
    goodbye_message = Column(Text, nullable=True)
    rules_text = Column(Text, nullable=True)

    antiflood_enabled = Column(Boolean, default=False)
    antiflood_limit = Column(Integer, default=10)
    antiflood_window = Column(Integer, default=10)
    antilink_enabled = Column(Boolean, default=False)
    ai_enabled = Column(Boolean, default=True)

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


class BanRecord(Base):
    """Stores bans so /unban and /banlist always work."""
    __tablename__ = "ban_records"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    username = Column(String(200), nullable=True)
    reason = Column(Text, nullable=True)
    banned_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class AddedUser(Base):
    __tablename__ = "added_users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    bot_id = Column(Integer, index=True)
    user_id = Column(BigInteger, index=True)
    added_by = Column(BigInteger, nullable=True)
    is_owner = Column(Boolean, default=False)
    added_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


Base.metadata.create_all(engine)


# Safe migration for existing sqlite DBs (adds missing columns if any)
def _safe_migrate():
    try:
        with engine.begin() as conn:
            for table, col, ddl in [
                ("bots", "ai_enabled", "ALTER TABLE bots ADD COLUMN ai_enabled BOOLEAN DEFAULT 1"),
                ("group_settings", "ai_enabled", "ALTER TABLE group_settings ADD COLUMN ai_enabled BOOLEAN DEFAULT 1"),
            ]:
                try:
                    conn.execute(sql_text(f"SELECT {col} FROM {table} LIMIT 1"))
                except Exception:
                    try:
                        conn.execute(sql_text(ddl))
                    except Exception:
                        pass
    except Exception:
        pass


_safe_migrate()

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
# PREMIUM EMOJIS (random on every reply)
# ============================================================
PREMIUM_EMOJIS = [
    "💎", "👑", "🔥", "✨", "⚡", "🌟", "💫", "🦅", "⚔️", "🛡️",
    "🚀", "💠", "🔮", "🏆", "⚜️", "🌠", "🦁", "🎯", "💥", "🥂",
    "👾", "🌌", "🧿", "⭐", "💐",
]


def rand_emoji() -> str:
    return random.choice(PREMIUM_EMOJIS)


def premium_wrap(text: str) -> str:
    """Wrap text with two random premium emojis."""
    if not text:
        return text
    return f"{rand_emoji()} {text.strip()} {rand_emoji()}"

# ============================================================
# FONT STYLES (locked — auto-applied only)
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
    style = (style or "bold_script").lower()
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
    return text


_font_cache: Dict[int, str] = {}


def get_font_style(bot_id: int) -> str:
    if bot_id in _font_cache:
        return _font_cache[bot_id]
    with SessionLocal() as s:
        b = s.get(BotRow, bot_id)
        style = (b.font_style if b and b.font_style else "bold_script")
    _font_cache[bot_id] = style
    return style


def set_font_style_cache(bot_id: int, style: str):
    _font_cache[bot_id] = style


def styled(text: str, bot_id: int) -> str:
    """Apply locked configured font."""
    try:
        return transform(text, get_font_style(bot_id))
    except Exception:
        return text


def bot_reply_text(text: str, bot_id: int, with_emoji: bool = True) -> str:
    """Convert text to locked font + wrap with premium emojis."""
    out = styled(text, bot_id)
    if with_emoji:
        # Only wrap if not already wrapped
        return f"{rand_emoji()} {out} {rand_emoji()}"
    return out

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
            s.add(g); s.commit(); s.refresh(g)
        elif chat_title and g.chat_title != chat_title:
            g.chat_title = chat_title; s.commit()
        return g


def _eff_welcome(bot_id, chat_id):
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        b = s.get(BotRow, bot_id)
    return (g.welcome_message if g and g.welcome_message else (b.welcome_message if b else None))


def _eff_goodbye(bot_id, chat_id):
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        b = s.get(BotRow, bot_id)
    return (g.goodbye_message if g and g.goodbye_message else (b.goodbye_message if b else None))


def _eff_rules(bot_id, chat_id):
    with SessionLocal() as s:
        g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
        b = s.get(BotRow, bot_id)
    return (g.rules_text if g and g.rules_text else (b.rules_text if b else None))


def is_added_user(bot_id: int, user_id: int) -> bool:
    with SessionLocal() as s:
        return bool(s.query(AddedUser).filter_by(bot_id=bot_id, user_id=user_id).first())


def get_bot_owner(bot_id: int) -> Optional[int]:
    with SessionLocal() as s:
        o = s.query(AddedUser).filter_by(bot_id=bot_id, is_owner=True).first()
        return o.user_id if o else None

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
                try: t.result()
                except Exception: n += 1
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
            try: await task
            except (asyncio.CancelledError, Exception): pass
        if bot:
            try: await bot.session.close()
            except Exception: pass
        log.info(f"Bot {bot_id} stopped")

    async def restart(self, bot_id: int):
        await self.stop(bot_id)
        b = get_bot(bot_id)
        if not b: return
        await self.start(bot_id, decrypt(b.token_encrypted.encode()))

    async def recover(self):
        with SessionLocal() as s:
            rows = [(b.id, decrypt(b.token_encrypted.encode()))
                    for b in s.query(BotRow).all()]
        for bot_id, token in rows:
            try: await self.start(bot_id, token)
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
        return u.id, u.first_name or str(u.id)
    if command.args:
        try:
            uid = int(command.args.split()[0])
            return uid, str(uid)
        except ValueError:
            return None, None
    return None, None


_flood: Dict[Tuple[int, int, int], List[float]] = {}


def _check_flood(bot_id, chat_id, user_id) -> bool:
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


_ai_last: Dict[Tuple[int, int, int], float] = {}
AI_COOLDOWN = 1.5


def _ai_can_reply(bot_id: int, chat_id: int, user_id: int) -> bool:
    key = (bot_id, chat_id, user_id)
    now = time.time()
    if now - _ai_last.get(key, 0) < AI_COOLDOWN:
        return False
    _ai_last[key] = now
    return True

# ============================================================
# GEMINI AI (supports AQ. + AIza keys, memory, fallback)
# ============================================================
_chat_history: Dict[Tuple[int, int], List[Dict]] = {}
HISTORY_MAX = 12  # messages kept per chat


def _history_add(bot_id: int, chat_id: int, role: str, text: str):
    key = (bot_id, chat_id)
    hist = _chat_history.setdefault(key, [])
    hist.append({"role": role, "parts": [{"text": text}]})
    if len(hist) > HISTORY_MAX:
        del hist[:-HISTORY_MAX]


async def _call_gemini_once(
    api_key: str,
    model: str,
    contents: List[Dict],
    system_prompt: Optional[str],
    temperature: float,
    max_tokens: int,
) -> Optional[str]:
    url = GEMINI_ENDPOINT.format(model=model)
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
        "Authorization": f"Bearer {api_key}",
    }
    body = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
            "topP": 0.95,
        },
    }
    if system_prompt:
        body["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    async with httpx.AsyncClient(timeout=40) as client:
        # Try header auth first (works for AQ. and AIza)
        r = await client.post(url, json=body, headers=headers)
        if r.status_code != 200 and api_key.startswith("AIza"):
            # Fallback query param for classic AIza keys
            r = await client.post(f"{url}?key={api_key}", json=body)
        if r.status_code != 200:
            log.warning(f"Gemini {r.status_code}: {r.text[:300]}")
            return None
        data = r.json()
        try:
            return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            return None


async def gemini_reply(
    api_key: str,
    user_text: str,
    user_name: str,
    bot_id: int,
    chat_id: int,
    system_prompt: Optional[str] = None,
    model: str = "gemini-2.0-flash",
    temperature: float = 0.9,
    max_tokens: int = 300,
) -> Optional[str]:
    _history_add(bot_id, chat_id, "user", f"{user_name}: {user_text}")
    hist = _chat_history.get((bot_id, chat_id), [])
    reply = await _call_gemini_once(
        api_key, model, hist, system_prompt, temperature, max_tokens
    )
    if reply:
        _history_add(bot_id, chat_id, "model", reply)
    return reply


async def ai_reply(bot_id: int, chat_id: int, text: str, user_name: str) -> Optional[str]:
    with SessionLocal() as s:
        b = s.get(BotRow, bot_id)
        if not b or not b.ai_enabled:
            return None
        if chat_id < 0:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=chat_id).first()
            if g and not g.ai_enabled:
                return None

        # Pick API key: bot saved key first, then env/hardcoded fallback
        keys: List[str] = []
        if b.ai_api_key_encrypted:
            try:
                keys.append(decrypt(b.ai_api_key_encrypted.encode()))
            except Exception:
                pass
        keys.extend(GEMINI_API_KEYS_FALLBACK)

        system = b.ai_system_prompt or (
            "You are HaRo Guard, a friendly and smart Telegram assistant. "
            "Reply logically to every message naturally. "
            "Keep replies concise (1-3 sentences) unless asked for detail. "
            "Use emojis occasionally. Match user's language — English, Hindi, or Hinglish. "
            "Never be offensive, never give harmful instructions."
        )
        model = b.ai_model or GEMINI_MODEL_DEFAULT
        try: temp = float(b.ai_temperature or "0.9")
        except Exception: temp = 0.9
        max_tok = b.ai_max_tokens or 300

    for key in keys:
        if not key:
            continue
        try:
            res = await gemini_reply(
                key, text, user_name, bot_id, chat_id,
                system, model, temp, max_tok,
            )
            if res:
                return res
        except Exception as e:
            log.warning(f"AI key failed: {e}")
            continue
    return None

# ============================================================
# TELEGRAM HANDLERS
# ============================================================
def register_handlers(dp: Dispatcher, bot_id: int):
    r = Router(name=f"bot-{bot_id}")

    # ---------- New member ----------
    @r.message(F.new_chat_members)
    async def on_new_member(msg: Message, bot: Bot):
        try: ensure_group(bot_id, msg.chat.id, msg.chat.title)
        except Exception: pass
        for member in msg.new_chat_members:
            if member.is_bot or member.id == bot.id: continue
            tmpl = _eff_welcome(bot_id, msg.chat.id) or "Welcome {name} to {chat}! 🎉"
            try:
                text = tmpl.format(
                    name=member.first_name or "friend",
                    username=f"@{member.username}" if member.username else member.first_name or "friend",
                    chat=msg.chat.title or "this group",
                    id=member.id,
                )
            except Exception:
                text = tmpl
            await msg.answer(bot_reply_text(text, bot_id))

    # ---------- Member left ----------
    @r.message(F.left_chat_member)
    async def on_member_left(msg: Message, bot: Bot):
        m = msg.left_chat_member
        if not m or m.is_bot: return
        tmpl = _eff_goodbye(bot_id, msg.chat.id) or "Goodbye {name} 👋"
        try:
            text = tmpl.format(
                name=m.first_name or "friend",
                username=f"@{m.username}" if m.username else m.first_name or "friend",
                chat=msg.chat.title or "this group",
                id=m.id,
            )
        except Exception:
            text = tmpl
        await msg.answer(bot_reply_text(text, bot_id))

    # ---------- /start ----------
    @r.message(Command("start"))
    async def cmd_start(msg: Message):
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💎 Help", callback_data="u:help"),
             InlineKeyboardButton(text="📜 Rules", callback_data="u:rules")],
            [InlineKeyboardButton(text="✨ Commands", callback_data="u:cmds"),
             InlineKeyboardButton(text="🔥 About", callback_data="u:about")],
        ])
        await msg.answer(
            "👑 <b>Welcome to HaRo Guard!</b> 💎\n\n"
            "✨ Your smart Telegram group assistant.\n"
            "💬 Send me any message — I reply logically with AI.\n"
            "🛡 Add me to a group + give admin rights for full power.",
            reply_markup=kb,
        )

    @r.callback_query(F.data.startswith("u:"))
    async def on_user_cb(cb: CallbackQuery):
        await cb.answer("✨")
        what = cb.data.split(":", 1)[1]
        if what == "help":
            await cb.message.answer(
                "💎 <b>Help</b>\n\n"
                "💬 Just message me — AI replies to everything.\n"
                "📜 /commands — full list + time\n"
                "🆔 /id — your ID\n"
                "👤 /info — your info\n"
                "📜 /rules — group rules\n"
                "📌 /notes — group notes"
            )
        elif what == "rules":
            txt = _eff_rules(bot_id, cb.message.chat.id) if cb.message.chat.type != "private" else None
            await cb.message.answer(bot_reply_text(txt or "No rules set yet. 💎", bot_id))
        elif what == "cmds":
            await cb.message.answer("💎 Use /commands to see everything.\n💬 Or just message me!")
        elif what == "about":
            await cb.message.answer(
                "💎 <b>HaRo Guard</b>\n"
                "✨ Smart group assistant + AI chat.\n"
                "🔥 Aiogram 3 + FastAPI + Gemini"
            )

    # ---------- /help ----------
    @r.message(Command("help"))
    async def cmd_help(msg: Message, bot: Bot):
        admin = await is_admin(msg, bot)
        text = (
            "💎 <b>Help</b>\n\n"
            "💬 Send any message — I reply with AI.\n\n"
            "👤 <b>User</b>\n"
            "/start — menu\n"
            "/commands — full list + time\n"
            "/help — this message\n"
            "/id — your ID\n"
            "/info — your info\n"
            "/rules — rules\n"
            "/notes — list notes\n"
            "/get &lt;name&gt; — fetch note\n"
            "/warnings — your warnings\n"
            "/ai &lt;question&gt; — ask AI\n"
        )
        if admin:
            text += (
                "\n🛡 <b>Admin</b>\n"
                "/setwelcome /setgoodbye /setrules\n"
                "/addfilter /delfilter /filters\n"
                "/savenote /delnote\n"
                "/warn /warnings /resetwarn\n"
                "/ban /unban /unbanall /banlist\n"
                "/kick /mute /unmute\n"
                "/purge /pin /unpin\n"
                "/antiflood /antilink /ai on|off\n"
                "/admins\n"
            )
        await msg.answer(text)

    # ---------- /commands ----------
    @r.message(Command("commands"))
    async def cmd_commands(msg: Message, bot: Bot):
        admin = await is_admin(msg, bot)
        owner_id = get_bot_owner(bot_id)
        is_owner = (msg.from_user.id == owner_id) if owner_id else False
        now = datetime.now().strftime("%d-%m-%Y %H:%M:%S")

        text = (
            "💎 <b>HaRo Guard — Commands</b>\n\n"
            "👤 <b>User</b>\n"
            "/start — menu\n"
            "/help — help\n"
            "/commands — this list\n"
            "/id — your ID\n"
            "/info — your info\n"
            "/rules — group rules\n"
            "/notes — notes list\n"
            "/get &lt;name&gt; — fetch note\n"
            "/warnings — your warnings\n"
            "/ai &lt;question&gt; — ask AI\n"
        )
        if admin:
            text += (
                "\n🛡 <b>Admin</b>\n"
                "/setwelcome &lt;text&gt;\n"
                "/setgoodbye &lt;text&gt;\n"
                "/setrules &lt;text&gt;\n"
                "/addfilter &lt;word&gt; &lt;reply&gt;\n"
                "/delfilter &lt;word&gt;\n"
                "/filters\n"
                "/savenote &lt;name&gt; &lt;content&gt;\n"
                "/delnote &lt;name&gt;\n"
                "/warn /warnings /resetwarn\n"
                "/ban /unban /unbanall /banlist\n"
                "/kick /mute /unmute\n"
                "/purge &lt;n&gt; /pin /unpin\n"
                "/antiflood on|off [limit] [window]\n"
                "/antilink on|off\n"
                "/ai on|off\n"
                "/admins\n"
            )
        if is_owner:
            text += (
                "\n👑 <b>Owner</b>\n"
                "/adduser &lt;id&gt;\n"
                "/deluser &lt;id&gt;\n"
                "/users\n"
            )
        text += f"\n⏰ <b>Time:</b> {now}"
        await msg.answer(text)

    # ---------- /id /info ----------
    @r.message(Command("id"))
    async def cmd_id(msg: Message):
        await msg.answer(
            f"💎 Chat ID: <code>{msg.chat.id}</code>\n"
            f"👤 Your ID: <code>{msg.from_user.id}</code>"
        )

    @r.message(Command("info"))
    async def cmd_info(msg: Message):
        u = msg.from_user
        await msg.answer(
            f"👤 <b>Your Info</b>\n"
            f"Name: {u.first_name or '-'}\n"
            f"Username: @{u.username or '-'}\n"
            f"ID: <code>{u.id}</code>\n"
            f"Language: {u.language_code or 'en'}"
        )

    # ---------- Rules ----------
    @r.message(Command("rules"))
    async def cmd_rules(msg: Message):
        if msg.chat.type == "private":
            return await msg.answer("💎 Rules are for groups only.")
        txt = _eff_rules(bot_id, msg.chat.id)
        await msg.answer(bot_reply_text(txt or "No rules set yet.", bot_id))

    @r.message(Command("setrules"))
    async def cmd_setrules(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        if not command.args:
            return await msg.answer("💎 Usage: <code>/setrules &lt;text&gt;</code>")
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.rules_text = command.args; s.commit()
        await msg.answer("✅ Rules updated. 💎")

    # ---------- Welcome / Goodbye ----------
    @r.message(Command("setwelcome"))
    async def cmd_setwelcome(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        if not command.args:
            return await msg.answer(
                "💎 Usage: <code>/setwelcome Welcome {name} to {chat}!</code>\n"
                "Placeholders: {name} {username} {chat} {id}\n"
                "Or <code>/setwelcome clear</code>"
            )
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.welcome_message = None if command.args.lower() == "clear" else command.args
            s.commit()
        await msg.answer("✅ Welcome updated. 💎")

    @r.message(Command("setgoodbye"))
    async def cmd_setgoodbye(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        if not command.args:
            return await msg.answer("💎 Usage: <code>/setgoodbye Goodbye {name}!</code>")
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.goodbye_message = None if command.args.lower() == "clear" else command.args
            s.commit()
        await msg.answer("✅ Goodbye updated. 💎")

    # ---------- Filters ----------
    @r.message(Command("addfilter"))
    async def cmd_addfilter(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        args = (command.args or "").split(maxsplit=1)
        if len(args) < 2:
            return await msg.answer("💎 Usage: <code>/addfilter &lt;word&gt; &lt;reply&gt;</code>")
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            existing = s.query(Filter).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, keyword=args[0].lower()
            ).first()
            if existing: existing.response = args[1]
            else: s.add(Filter(bot_id=bot_id, chat_id=msg.chat.id,
                               keyword=args[0].lower(), response=args[1]))
            s.commit()
        await msg.answer(f"✅ Filter saved: <code>{args[0]}</code>")

    @r.message(Command("delfilter"))
    async def cmd_delfilter(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        if not command.args:
            return await msg.answer("💎 Usage: <code>/delfilter &lt;word&gt;</code>")
        with SessionLocal() as s:
            f = s.query(Filter).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, keyword=command.args.strip().lower()
            ).first()
            if f:
                s.delete(f); s.commit()
                await msg.answer(f"✅ Removed <code>{command.args}</code>.")
            else:
                await msg.answer("❌ Not found.")

    @r.message(Command("filters"))
    async def cmd_filters(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        with SessionLocal() as s:
            fs = s.query(Filter).filter_by(bot_id=bot_id, chat_id=msg.chat.id).all()
        if not fs:
            return await msg.answer("💎 No filters set.")
        await msg.answer("💎 <b>Filters</b>\n" + "\n".join(
            f"• <code>{f.keyword}</code> → {f.response[:60]}" for f in fs
        ))

    # ---------- Notes ----------
    @r.message(Command("savenote"))
    async def cmd_savenote(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        args = (command.args or "").split(maxsplit=1)
        if len(args) < 2:
            return await msg.answer("💎 Usage: <code>/savenote &lt;name&gt; &lt;content&gt;</code>")
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            existing = s.query(Note).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, name=args[0].lower()
            ).first()
            if existing: existing.content = args[1]
            else: s.add(Note(bot_id=bot_id, chat_id=msg.chat.id,
                             name=args[0].lower(), content=args[1]))
            s.commit()
        await msg.answer(f"✅ Note saved: <code>{args[0]}</code>")

    @r.message(Command("delnote"))
    async def cmd_delnote(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        if not command.args:
            return await msg.answer("💎 Usage: <code>/delnote &lt;name&gt;</code>")
        with SessionLocal() as s:
            n = s.query(Note).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, name=command.args.strip().lower()
            ).first()
            if n:
                s.delete(n); s.commit()
                await msg.answer(f"✅ Removed <code>{command.args}</code>.")
            else:
                await msg.answer("❌ Not found.")

    @r.message(Command("notes"))
    async def cmd_notes(msg: Message):
        if msg.chat.type == "private":
            return await msg.answer("💎 Group only.")
        with SessionLocal() as s:
            ns = s.query(Note).filter_by(bot_id=bot_id, chat_id=msg.chat.id).all()
        if not ns:
            return await msg.answer("💎 No notes yet.")
        await msg.answer("📌 <b>Notes</b>\n" + "\n".join(f"• <code>{n.name}</code>" for n in ns))

    @r.message(Command("get"))
    async def cmd_get(msg: Message, command: CommandObject):
        if msg.chat.type == "private": return
        if not command.args:
            return await msg.answer("💎 Usage: <code>/get &lt;name&gt;</code>")
        with SessionLocal() as s:
            n = s.query(Note).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, name=command.args.strip().lower()
            ).first()
        if not n:
            return await msg.answer("❌ Not found.")
        await msg.answer(bot_reply_text(n.content, bot_id))

    # ---------- Warnings ----------
    @r.message(Command("warn"))
    async def cmd_warn(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer("💎 Reply to a user or <code>/warn &lt;id&gt; [reason]</code>")
        reason = command.args or "no reason"
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            s.add(Warning(bot_id=bot_id, chat_id=msg.chat.id,
                          user_id=uid, username=name, reason=reason))
            s.commit()
            count = s.query(func.count(Warning.id)).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, user_id=uid).scalar()
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            limit = g.warn_limit if g else 3
        await msg.answer(f"⚠️ <b>{name}</b> warned ({count}/{limit}). Reason: {reason}")
        if count >= limit:
            try:
                await bot.ban_chat_member(msg.chat.id, uid)
                with SessionLocal() as s:
                    s.add(BanRecord(bot_id=bot_id, chat_id=msg.chat.id,
                                    user_id=uid, username=name, reason="Max warnings"))
                    s.query(Warning).filter_by(
                        bot_id=bot_id, chat_id=msg.chat.id, user_id=uid).delete()
                    s.commit()
                await msg.answer(f"🚫 <b>{name}</b> banned (max warnings reached).")
            except Exception as e:
                await msg.answer(f"❌ Auto-ban failed: {e}")

    @r.message(Command("warnings"))
    async def cmd_warnings(msg: Message, command: CommandObject):
        if msg.chat.type == "private": return
        uid, name = get_target(msg, command)
        if not uid:
            uid = msg.from_user.id
            name = msg.from_user.first_name or str(uid)
        with SessionLocal() as s:
            ws = s.query(Warning).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, user_id=uid).all()
        if not ws:
            return await msg.answer(f"✅ <b>{name}</b> has no warnings.")
        await msg.answer(f"⚠️ <b>{name}</b> warnings ({len(ws)}):\n" +
                         "\n".join(f"{i+1}. {w.reason or '-'}" for i, w in enumerate(ws)))

    @r.message(Command("resetwarn"))
    async def cmd_resetwarn(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer("💎 Reply to a user or <code>/resetwarn &lt;id&gt;</code>")
        with SessionLocal() as s:
            s.query(Warning).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id, user_id=uid).delete()
            s.commit()
        await msg.answer(f"✅ Warnings reset for <b>{name}</b>.")

    # ---------- MODERATION (BAN / UNBAN ACTIVE) ----------
    @r.message(Command("ban"))
    async def cmd_ban(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer("💎 Reply or <code>/ban &lt;id&gt;</code>")
        reason = "no reason"
        if command.args:
            parts = command.args.split(maxsplit=1)
            if len(parts) > 1: reason = parts[1]
        try:
            await bot.ban_chat_member(msg.chat.id, uid)
            with SessionLocal() as s:
                s.add(BanRecord(bot_id=bot_id, chat_id=msg.chat.id,
                                user_id=uid, username=name, reason=reason))
                s.commit()
            await msg.answer(f"🚫 <b>{name}</b> banned. Reason: {reason}")
        except Exception as e:
            await msg.answer(f"❌ Ban failed: {e}")

    @r.message(Command("unban"))
    async def cmd_unban(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only (group use).")
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer(
                "💎 <b>Unban Usage:</b>\n"
                "• Reply to a user with <code>/unban</code>\n"
                "• Or <code>/unban &lt;user_id&gt;</code>"
            )
        try:
            # Unban from Telegram
            await bot.unban_chat_member(msg.chat.id, uid, only_if_banned=False)
            # Also restore permissions in case they were muted/restricted
            try:
                await bot.restrict_chat_member(
                    msg.chat.id, uid,
                    permissions=ChatPermissions(
                        can_send_messages=True,
                        can_send_media_messages=True,
                        can_send_other_messages=True,
                        can_add_web_page_previews=True,
                    )
                )
            except Exception:
                pass
            # Remove from DB
            with SessionLocal() as s:
                s.query(BanRecord).filter_by(
                    bot_id=bot_id, chat_id=msg.chat.id, user_id=uid
                ).delete()
                s.commit()
            await msg.answer(f"✅ <b>{name}</b> (<code>{uid}</code>) unbanned & unmuted! 💎")
        except Exception as e:
            await msg.answer(f"❌ Unban failed: {e}\n\nMake sure bot has <b>Ban users</b> permission.")

    @r.message(Command("banlist"))
    async def cmd_banlist(msg: Message, bot: Bot):
        if msg.chat.type == "private": return
        if not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        with SessionLocal() as s:
            bans = s.query(BanRecord).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id
            ).all()
        if not bans:
            return await msg.answer("✅ No banned users recorded.")
        lines = [f"{i+1}. <code>{b.user_id}</code> — {b.username or '-'} ({b.reason or '-'})"
                 for i, b in enumerate(bans[-50:])]
        await msg.answer(f"🚫 <b>Banned Users ({len(bans)})</b>\n" + "\n".join(lines))

    @r.message(Command("unbanall"))
    async def cmd_unbanall(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot):
            return await msg.answer("🚫 Admin only.")
        with SessionLocal() as s:
            bans = s.query(BanRecord).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id).all()
            ids = [b.user_id for b in bans]
        if not ids:
            return await msg.answer("✅ Ban list is empty.")
        ok = 0
        for uid in ids:
            try:
                await bot.unban_chat_member(msg.chat.id, uid, only_if_banned=False)
                ok += 1
            except Exception:
                pass
        with SessionLocal() as s:
            s.query(BanRecord).filter_by(
                bot_id=bot_id, chat_id=msg.chat.id).delete()
            s.commit()
        await msg.answer(f"✅ Unbanned {ok}/{len(ids)} users. 💎")

    @r.message(Command("kick"))
    async def cmd_kick(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer("💎 Reply or <code>/kick &lt;id&gt;</code>")
        try:
            await bot.ban_chat_member(msg.chat.id, uid)
            await bot.unban_chat_member(msg.chat.id, uid, only_if_banned=True)
            await msg.answer(f"👢 <b>{name}</b> kicked.")
        except Exception as e:
            await msg.answer(f"❌ Kick failed: {e}")

    @r.message(Command("mute"))
    async def cmd_mute(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer("💎 Reply or <code>/mute &lt;id&gt;</code>")
        try:
            await bot.restrict_chat_member(
                msg.chat.id, uid,
                permissions=ChatPermissions(can_send_messages=False)
            )
            await msg.answer(f"🔇 <b>{name}</b> muted.")
        except Exception as e:
            await msg.answer(f"❌ Mute failed: {e}")

    @r.message(Command("unmute"))
    async def cmd_unmute(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        uid, name = get_target(msg, command)
        if not uid:
            return await msg.answer("💎 Reply or <code>/unmute &lt;id&gt;</code>")
        try:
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
            await msg.answer(f"❌ Unmute failed: {e}")

    @r.message(Command("purge"))
    async def cmd_purge(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        try:
            n = int(command.args or "10")
        except ValueError:
            return await msg.answer("💎 Usage: <code>/purge &lt;count&gt;</code>")
        n = min(max(n, 1), 100)
        deleted = 0
        for i in range(1, n + 1):
            try:
                await bot.delete_message(msg.chat.id, msg.message_id - i)
                deleted += 1
            except Exception:
                pass
        try: await msg.delete()
        except Exception: pass
        rep = await msg.answer(f"🧹 Deleted {deleted} messages.")
        await asyncio.sleep(3)
        try: await rep.delete()
        except Exception: pass

    @r.message(Command("pin"))
    async def cmd_pin(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        if msg.reply_to_message:
            try:
                await bot.pin_chat_message(msg.chat.id, msg.reply_to_message.message_id)
                await msg.answer("📌 Pinned. 💎")
            except Exception as e:
                await msg.answer(f"❌ {e}")

    @r.message(Command("unpin"))
    async def cmd_unpin(msg: Message, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        try:
            await bot.unpin_chat_message(msg.chat.id)
            await msg.answer("📌 Unpinned.")
        except Exception as e:
            await msg.answer(f"❌ {e}")

    @r.message(Command("admins"))
    async def cmd_admins(msg: Message, bot: Bot):
        if msg.chat.type == "private": return
        try:
            admins = await bot.get_chat_administrators(msg.chat.id)
            lines = []
            for a in admins:
                u = a.user
                role = "👑" if a.status == ChatMemberStatus.CREATOR else "🛡"
                lines.append(f"{role} {u.first_name or '-'} @{u.username or '-'} (<code>{u.id}</code>)")
            await msg.answer("🛡 <b>Admins</b>\n" + "\n".join(lines))
        except Exception as e:
            await msg.answer(f"❌ {e}")

    # ---------- Protection toggles ----------
    @r.message(Command("antiflood"))
    async def cmd_antiflood(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        args = (command.args or "").split()
        if not args or args[0].lower() not in ("on", "off"):
            return await msg.answer("💎 Usage: <code>/antiflood on|off [limit] [window]</code>")
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.antiflood_enabled = args[0].lower() == "on"
            if len(args) >= 2:
                try: g.antiflood_limit = int(args[1])
                except: pass
            if len(args) >= 3:
                try: g.antiflood_window = int(args[2])
                except: pass
            s.commit()
        await msg.answer(f"✅ Anti-flood {'ON' if args[0].lower()=='on' else 'OFF'}")

    @r.message(Command("antilink"))
    async def cmd_antilink(msg: Message, command: CommandObject, bot: Bot):
        if msg.chat.type == "private" or not await is_admin(msg, bot): return
        args = (command.args or "").split()
        if not args or args[0].lower() not in ("on", "off"):
            return await msg.answer("💎 Usage: <code>/antilink on|off</code>")
        ensure_group(bot_id, msg.chat.id, msg.chat.title)
        with SessionLocal() as s:
            g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
            g.antilink_enabled = args[0].lower() == "on"; s.commit()
        await msg.answer(f"✅ Anti-link {'ON' if args[0].lower()=='on' else 'OFF'}")

    # ---------- /ai ----------
    @r.message(Command("ai"))
    async def cmd_ai(msg: Message, command: CommandObject, bot: Bot):
        args = (command.args or "").split(maxsplit=1)
        if not args:
            return await msg.answer(
                "💎 <b>AI</b>\n\n"
                "/ai on|off — toggle auto-reply (admin)\n"
                "/ai &lt;question&gt; — ask anything"
            )
        if args[0].lower() in ("on", "off"):
            if msg.chat.type != "private" and not await is_admin(msg, bot):
                return await msg.answer("🚫 Admin only.")
            if msg.chat.type != "private":
                ensure_group(bot_id, msg.chat.id, msg.chat.title)
                with SessionLocal() as s:
                    g = s.query(GroupSetting).filter_by(bot_id=bot_id, chat_id=msg.chat.id).first()
                    g.ai_enabled = args[0].lower() == "on"; s.commit()
            else:
                with SessionLocal() as s:
                    b = s.get(BotRow, bot_id)
                    if b:
                        b.ai_enabled = args[0].lower() == "on"; s.commit()
            return await msg.answer(f"✅ AI auto-reply {'ON' if args[0].lower()=='on' else 'OFF'}")

        reply = await ai_reply(bot_id, msg.chat.id, command.args, msg.from_user.first_name or "user")
        if reply:
            await msg.reply(bot_reply_text(reply, bot_id))
        else:
            await msg.answer("❌ AI not responding. Check API key in website / logs.")

    # ---------- Owner: /adduser /deluser /users ----------
    @r.message(Command("adduser"))
    async def cmd_adduser(msg: Message, command: CommandObject):
        if msg.chat.type != "private":
            return await msg.answer("💎 Use this in private chat only.")
        sender = msg.from_user.id
        with SessionLocal() as s:
            owner = s.query(AddedUser).filter_by(bot_id=bot_id, is_owner=True).first()
            if not owner:
                if OWNER_TELEGRAM_ID and sender != OWNER_TELEGRAM_ID:
                    return await msg.answer("🚫 Only the configured owner can claim this bot.")
                s.add(AddedUser(bot_id=bot_id, user_id=sender, is_owner=True, added_by=sender))
                s.commit()
                return await msg.answer(
                    f"👑 <b>You are now the bot owner!</b>\n"
                    f"Your ID: <code>{sender}</code>\n\n"
                    f"💎 You can chat freely + add users:\n"
                    f"<code>/adduser &lt;id&gt;</code>\n"
                    f"<code>/deluser &lt;id&gt;</code>\n"
                    f"/users"
                )
            if sender != owner.user_id:
                return await msg.answer("🚫 Only the bot owner can add users.")
            if not command.args:
                if s.query(AddedUser).filter_by(bot_id=bot_id, user_id=sender).first():
                    return await msg.answer("💎 Already added.")
                s.add(AddedUser(bot_id=bot_id, user_id=sender, added_by=sender))
                s.commit()
                return await msg.answer(f"✅ Added <code>{sender}</code>")
            try:
                target = int(command.args.split()[0])
            except ValueError:
                return await msg.answer("❌ Invalid ID. Usage: <code>/adduser &lt;id&gt;</code>")
            if s.query(AddedUser).filter_by(bot_id=bot_id, user_id=target).first():
                return await msg.answer("💎 Already added.")
            s.add(AddedUser(bot_id=bot_id, user_id=target, added_by=sender))
            s.commit()
        await msg.answer(f"✅ User <code>{target}</code> added. They can now chat with me. 💎")

    @r.message(Command("deluser"))
    async def cmd_deluser(msg: Message, command: CommandObject):
        if msg.chat.type != "private": return
        sender = msg.from_user.id
        owner_id = get_bot_owner(bot_id)
        if not owner_id or sender != owner_id:
            return await msg.answer("🚫 Owner only.")
        if not command.args:
            return await msg.answer("💎 Usage: <code>/deluser &lt;id&gt;</code>")
        try:
            target = int(command.args.split()[0])
        except ValueError:
            return await msg.answer("❌ Invalid ID.")
        if target == sender:
            return await msg.answer("❌ Cannot remove yourself (owner).")
        with SessionLocal() as s:
            au = s.query(AddedUser).filter_by(bot_id=bot_id, user_id=target).first()
            if au:
                s.delete(au); s.commit()
                await msg.answer(f"✅ Removed <code>{target}</code>.")
            else:
                await msg.answer("❌ Not found.")

    @r.message(Command("users"))
    async def cmd_users(msg: Message):
        if msg.chat.type != "private": return
        owner_id = get_bot_owner(bot_id)
        if not owner_id or msg.from_user.id != owner_id:
            return await msg.answer("🚫 Owner only.")
        with SessionLocal() as s:
            users = s.query(AddedUser).filter_by(bot_id=bot_id).all()
        if not users:
            return await msg.answer("💎 No users added.")
        lines = []
        for u in users:
            icon = "👑" if u.is_owner else "👤"
            lines.append(f"{icon} <code>{u.user_id}</code>")
        await msg.answer(f"💎 <b>Added Users ({len(users)})</b>\n" + "\n".join(lines))

    # ---------- MAIN MESSAGE CATCHER (AI replies to EVERY message) ----------
    @r.message(F.text)
    async def on_text(msg: Message, bot: Bot):
        if msg.text.startswith("/"):
            return
        if msg.from_user and msg.from_user.is_bot:
            return
        try:
            me = await bot.get_me()
            if msg.from_user and msg.from_user.id == me.id:
                return
        except Exception:
            return

        admin = await is_admin(msg, bot)

        # Protections (non-admin)
        if not admin:
            if _check_flood(bot_id, msg.chat.id, msg.from_user.id):
                try:
                    await bot.restrict_chat_member(
                        msg.chat.id, msg.from_user.id,
                        permissions=ChatPermissions(can_send_messages=False)
                    )
                    await msg.answer(f"🚫 Flood detected — {msg.from_user.first_name} muted. 🔇")
                except Exception:
                    pass
                return

            g = get_group(bot_id, msg.chat.id)
            if g and g.antilink_enabled and has_link(msg.text):
                try:
                    await msg.delete()
                    await msg.answer(f"🚫 Links not allowed, {msg.from_user.first_name or 'user'}.")
                except Exception:
                    pass
                return

        # Filters first
        with SessionLocal() as s:
            fs = s.query(Filter).filter_by(bot_id=bot_id, chat_id=msg.chat.id).all()
        lower = msg.text.lower()
        for f in fs:
            if f.keyword in lower:
                await msg.answer(bot_reply_text(f.response, bot_id))
                return

        # Private chat access control
        if msg.chat.type == "private":
            if not is_added_user(bot_id, msg.from_user.id):
                await msg.answer(
                    f"{rand_emoji()} <b>Access Restricted</b> {rand_emoji()}\n\n"
                    f"🔒 This is a private bot. The owner must add you first.\n"
                    f"💎 Your ID: <code>{msg.from_user.id}</code>\n"
                    f"Tell the owner to run <code>/adduser {msg.from_user.id}</code>"
                )
                return

        # AI replies to EVERY message (with cooldown)
        if not _ai_can_reply(bot_id, msg.chat.id, msg.from_user.id):
            return

        reply = await ai_reply(bot_id, msg.chat.id, msg.text, msg.from_user.first_name or "user")
        if reply:
            await msg.reply(bot_reply_text(reply, bot_id))

    dp.include_router(r)

# ============================================================
# AUTH
# ============================================================
serializer = URLSafeTimedSerializer(SESSION_SECRET, salt="haro-session")


def make_session() -> str:
    return serializer.dumps({"u": "owner", "t": int(time.time())})


def verify_session(token: Optional[str]) -> bool:
    if not token: return False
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


@app.get("/api/bots")
async def api_list_bots(_=Depends(require_owner)):
    with SessionLocal() as s:
        rows = s.query(BotRow).all()
        return [{
            "id": b.id, "name": b.name, "username": b.username,
            "telegram_id": b.telegram_id,
            "status": manager.status(b.id),
            "font_style": b.font_style or "bold_script",
            "welcome_message": b.welcome_message or "",
            "goodbye_message": b.goodbye_message or "",
            "rules_text": b.rules_text or "",
            "ai_enabled": bool(b.ai_enabled),
            "ai_provider": b.ai_provider or "gemini",
            "ai_base_url": b.ai_base_url or "",
            "ai_has_key": bool(b.ai_api_key_encrypted),
            "ai_model": b.ai_model or "gemini-2.0-flash",
            "ai_system_prompt": b.ai_system_prompt or "",
            "ai_temperature": b.ai_temperature or "0.9",
            "ai_max_tokens": b.ai_max_tokens or 300,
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
        try: await bot.session.close()
        except: pass

    with SessionLocal() as s:
        if s.query(BotRow).filter_by(telegram_id=me.id).first():
            raise HTTPException(409, "Bot already registered")
        b = BotRow(
            name=name or me.first_name,
            username=me.username,
            telegram_id=me.id,
            token_encrypted=encrypt(token).decode(),
            font_style="bold_script",
            ai_enabled=True,
            ai_provider="gemini",
            ai_model="gemini-2.0-flash",
            ai_temperature="0.9",
            ai_max_tokens=300,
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
            for model in (GroupSetting, Filter, Note, Warning, BanRecord, AddedUser):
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
                setattr(b, key, (payload[key] or None))

        if "ai_enabled" in payload:
            b.ai_enabled = bool(payload["ai_enabled"])

        if "ai_api_key" in payload:
            v = payload["ai_api_key"]
            if v: b.ai_api_key_encrypted = encrypt(v).decode()
            elif payload.get("ai_api_key_clear"): b.ai_api_key_encrypted = None

        if "ai_temperature" in payload:
            try: b.ai_temperature = str(float(payload["ai_temperature"]))
            except: pass
        if "ai_max_tokens" in payload:
            try: b.ai_max_tokens = int(payload["ai_max_tokens"])
            except: pass

        s.commit()
    return {"ok": True}


@app.post("/api/ai/test")
async def api_ai_test(payload: dict, _=Depends(require_owner)):
    key = (payload.get("api_key") or "").strip() or (GEMINI_API_KEYS_FALLBACK[0] if GEMINI_API_KEYS_FALLBACK else "")
    model = (payload.get("model") or GEMINI_MODEL_DEFAULT).strip()
    if not key:
        return {"ok": False, "detail": "No API key"}
    res = await _call_gemini_once(
        key, model,
        [{"role": "user", "parts": [{"text": "Say hello in 3 words."}]}],
        None, 0.5, 30,
    )
    if res:
        return {"ok": True, "reply": res}
    return {"ok": False, "detail": "Gemini rejected the request. Check API key or model."}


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
