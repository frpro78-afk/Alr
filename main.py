"""
HaRo Guard — main.py
All backend in one file: FastAPI + Aiogram bot manager + auth + DB + fonts.
"""

import os, sys, asyncio, logging, time
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from passlib.hash import bcrypt
from cryptography.fernet import Fernet
from itsdangerous import URLSafeTimedSerializer

from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, func
from sqlalchemy.orm import declarative_base, sessionmaker

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from aiogram.client.default import DefaultBotProperties

# ============================================================
# ENV + LOGGING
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
        sys.exit(f"❌ Missing env variable: {name}")
    return v


ENCRYPTION_KEY = _require("ENCRYPTION_KEY").encode()
try:
    FERNET = Fernet(ENCRYPTION_KEY)
except Exception as e:
    sys.exit(f"❌ ENCRYPTION_KEY invalid ({e}). Must be 44-char Fernet key.")

OWNER_PASSWORD_HASH = _require("OWNER_PASSWORD_HASH")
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
    telegram_id = Column(Integer, unique=True, nullable=False)
    token_encrypted = Column(Text, nullable=False)
    font_style = Column(String(50), default="bold")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


Base.metadata.create_all(engine)

# ============================================================
# CRYPTO
# ============================================================
def encrypt(s: str) -> bytes:
    return FERNET.encrypt(s.encode())


def decrypt(b: bytes) -> str:
    return FERNET.decrypt(b).decode()

# ============================================================
# FONT STYLES
# ============================================================
def _build(upper_start, lower_start, digit_start=None):
    m = {}
    for i in range(26):
        m[chr(65 + i)] = chr(upper_start + i)
        m[chr(97 + i)] = chr(lower_start + i)
    if digit_start:
        for i in range(10):
            m[chr(48 + i)] = chr(digit_start + i)
    return m


STYLES = {
    "bold":            _build(0x1D400, 0x1D41A, 0x1D7CE),
    "italic":          _build(0x1D434, 0x1D44E),
    "bold_italic":     _build(0x1D468, 0x1D482),
    "monospace":       _build(0x1D670, 0x1D68A, 0x1D7F6),
    "script":          _build(0x1D49C, 0x1D4B6),
    "bold_script":     _build(0x1D4D0, 0x1D4EA),
    "fraktur":         _build(0x1D504, 0x1D51E),
    "double_struck":   _build(0x1D538, 0x1D552, 0x1D7D8),
    "sans_bold":       _build(0x1D5D4, 0x1D5EE, 0x1D7EC),
    "sans_italic":     _build(0x1D608, 0x1D622, 0x1D7E2),
}

# Unicode gap fixes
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


def _fullwidth(text: str) -> str:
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


def _smallcaps(text: str) -> str:
    m = {"a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ",
         "g": "ɢ", "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ",
         "m": "ᴍ", "n": "ɴ", "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ",
         "s": "s", "t": "ᴛ", "u": "ᴜ", "v": "ᴠ", "w": "ᴡ", "x": "x",
         "y": "ʏ", "z": "ᴢ"}
    return "".join(m.get(ch.lower(), ch) for ch in text)


def _circle(text: str) -> str:
    out = []
    for ch in text:
        c = ord(ch)
        if 65 <= c <= 90:
            out.append(chr(0x24B6 + c - 65))
        elif 97 <= c <= 122:
            out.append(chr(0x24D0 + c - 97))
        elif 48 <= c <= 57:
            out.append(chr(0x2460 + c - 49))
        else:
            out.append(ch)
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


# ============================================================
# CONFIG CACHE
# ============================================================
_font_cache: dict[int, str] = {}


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


# ============================================================
# BOT MANAGER
# ============================================================
class BotManager:
    def __init__(self):
        self.workers: dict[int, asyncio.Task] = {}
        self.bots: dict[int, Bot] = {}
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
            _register_handlers(dp, bot_id)
            self.bots[bot_id] = bot
            task = asyncio.create_task(self._run(bot, dp), name=f"bot-{bot_id}")
            self.workers[bot_id] = task
            log.info(f"✅ Bot {bot_id} worker started")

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
        with SessionLocal() as s:
            b = s.get(BotRow, bot_id)
            if not b:
                return
            token = decrypt(b.token_encrypted.encode())
        await self.start(bot_id, token)

    async def recover(self):
        with SessionLocal() as s:
            bots = s.query(BotRow).all()
            data = [(b.id, decrypt(b.token_encrypted.encode())) for b in bots]
        for bot_id, token in data:
            try:
                await self.start(bot_id, token)
            except Exception as e:
                log.exception(f"Recovery failed for bot {bot_id}: {e}")

    async def shutdown_all(self):
        for bid in list(self.workers.keys()):
            await self.stop(bid)


manager = BotManager()


# ============================================================
# TELEGRAM HANDLERS
# ============================================================
def _register_handlers(dp: Dispatcher, bot_id: int):
    r = Router()

    @r.message(Command("start"))
    async def cmd_start(msg: Message):
        await msg.answer(
            "<b>Welcome to HaRo Guard!</b>\n\n"
            "Your smart Telegram group assistant.\n\n"
            "Try /fonts or /font bold Hello"
        )

    @r.message(Command("help"))
    async def cmd_help(msg: Message):
        await msg.answer(
            "<b>Commands</b>\n"
            "/font &lt;style&gt; &lt;text&gt; — transform text\n"
            "/fonts — list font styles\n"
            "/fontstyle &lt;style&gt; — set default style (admin)\n"
        )

    @r.message(Command("fonts"))
    async def cmd_fonts(msg: Message):
        styles = ", ".join(f"<code>{s}</code>" for s in AVAILABLE_STYLES)
        await msg.answer(f"Available styles:\n{styles}")

    @r.message(Command("font"))
    async def cmd_font(msg: Message, command: CommandObject):
        args = (command.args or "").split(maxsplit=1)
        if len(args) < 2:
            await msg.answer(
                "Usage: <code>/font &lt;style&gt; &lt;text&gt;</code>\n"
                "Example: <code>/font bold Hello</code>"
            )
            return
        style, text = args[0].lower(), args[1]
        try:
            out = transform(text, style)
            await msg.answer(out)
        except ValueError as e:
            await msg.answer(f"❌ {e}")

    @r.message(Command("fontstyle"))
    async def cmd_fontstyle(msg: Message, command: CommandObject):
        is_admin = True
        if msg.chat.type != "private":
            try:
                m = await msg.chat.get_member(msg.from_user.id)
                is_admin = m.status in ("administrator", "creator")
            except Exception:
                is_admin = False
        if not is_admin:
            await msg.answer("🚫 Admin only.")
            return

        if not command.args:
            current = get_font_style(bot_id)
            await msg.answer(f"Current default style: <b>{current}</b>")
            return

        style = command.args.strip().lower()
        if style not in AVAILABLE_STYLES:
            await msg.answer(f"❌ Unknown style. Available: {', '.join(AVAILABLE_STYLES)}")
            return

        set_font_style_cache(bot_id, style)
        with SessionLocal() as s:
            b = s.get(BotRow, bot_id)
            if b:
                b.font_style = style
                s.commit()
        await msg.answer(f"✅ Default style set to <b>{style}</b>")

    dp.include_router(r)


# ============================================================
# SESSION / AUTH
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


_login_attempts: dict[str, list[float]] = {}


def rate_limit_ok(ip: str) -> bool:
    now = time.time()
    hits = [t for t in _login_attempts.get(ip, []) if now - t < 300]
    _login_attempts[ip] = hits
    return len(hits) < 10


# ============================================================
# FASTAPI APP
# ============================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("🚀 Startup — recovering bots")
    await manager.recover()
    yield
    log.info("🛑 Shutdown — stopping all bots")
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


# ---------- Auth API ----------
@app.post("/api/login")
async def api_login(request: Request, payload: dict):
    ip = request.client.host if request.client else "unknown"
    if not rate_limit_ok(ip):
        raise HTTPException(429, "Too many attempts")
    pwd = payload.get("password", "")
    if not bcrypt.verify(pwd, OWNER_PASSWORD_HASH):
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


# ---------- Bot API ----------
@app.get("/api/bots")
async def api_list_bots(_=Depends(require_owner)):
    with SessionLocal() as s:
        bots = s.query(BotRow).all()
        return [{
            "id": b.id,
            "name": b.name,
            "username": b.username,
            "telegram_id": b.telegram_id,
            "status": manager.status(b.id),
            "font_style": b.font_style or "bold",
        } for b in bots]


@app.post("/api/bots")
async def api_add_bot(payload: dict, _=Depends(require_owner)):
    name = (payload.get("name") or "").strip() or None
    token = (payload.get("token") or "").strip()
    if not token:
        raise HTTPException(400, "Token required")

    # Validate via getMe BEFORE saving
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
        existing = s.query(BotRow).filter_by(telegram_id=me.id).first()
        if existing:
            raise HTTPException(409, "Bot already registered")
        b = BotRow(
            name=name or me.first_name,
            username=me.username,
            telegram_id=me.id,
            token_encrypted=encrypt(token).decode(),
            font_style="bold",
        )
        s.add(b)
        s.commit()
        s.refresh(b)
        bot_id = b.id

    await manager.start(bot_id, token)

    return {
        "id": bot_id,
        "username": me.username,
        "telegram_id": me.id,
        "status": "running",
    }


@app.post("/api/bots/{bot_id}/restart")
async def api_restart_bot(bot_id: int, _=Depends(require_owner)):
    with SessionLocal() as s:
        if not s.get(BotRow, bot_id):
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
