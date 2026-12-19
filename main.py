"""
Premium Telegram Bot — Group Giveaway + 3-Tier Cards
======================================================
Env:
    BOT_TOKEN     required
    OWNER_ID      default 9281506951
    DATABASE_URL  default sqlite+aiosqlite:///./bot.db
    ADMIN_KEY     default "owner123"
    PORT          Render sets this
"""
import asyncio, html, io, os, random, re
from datetime import datetime, timedelta
from pathlib import Path

import uvicorn
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile, CallbackQuery, ChatMemberUpdated, ChatPermissions,
    InlineKeyboardButton, InlineKeyboardMarkup, Message,
)
from fastapi import FastAPI, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer,
    String, Text, UniqueConstraint, delete, func, select,
)
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

# ═════════════════════════════════════════════════════════════════════════
BOT_TOKEN_ENV = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "9281506951"))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
WEB_PORT = int(os.getenv("PORT") or os.getenv("WEB_PORT") or "8000")
ADMIN_KEY = os.getenv("ADMIN_KEY", "owner123")
TEMPLATES = Path(__file__).parent / "templates"

# ═════════════════════════════════════════════════════════════════════════
CUSTOM_EMOJIS = {
    "heart":"5222133680167741035","bow":"5222006059509509203","bow2":"5224447838611598741",
    "ring":"5222180327807548382","bow3":"5222228787923546489","cute":"5221954751830191413",
    "star_eyes":"5222277290989218550","white_heart":"5222222646120310626",
    "star_eyes2":"5221945049499069567","moon":"5222035742028493598",
    "crown":"5224365980829905130","check":"5222190403800823917",
    "white_heart2":"5224402947613421277","black_heart":"5221986895365435215",
    "heart2":"5222187697971425992","star_eyes3":"5222013382428751064",
    "hair":"5224688519988930392","dark_moon":"5222374791041804899",
    "heart3":"5222149189294648055","cherry":"5222067520491516903",
    "rose":"5224635691891192167","kiss":"5222186482495682018",
    "heart4":"5222018570749244049","kiss2":"5224361595668294499",
    "kiss3":"5222100656164202205","strawberry":"5222408274606843198",
    "strawberry2":"5221938847566294247","star_eyes4":"5222117969177372338",
    "anatomical_heart":"5222378596382829231","strawberry3":"5221970729108530071",
    "rose2":"5222160588137852070","black_heart2":"5221973920269236171",
    "strawberry4":"5224557407522289201","rose3":"5222478286868738592",
    "star":"5222112746497143706","butterfly":"5224588245387472289",
    "star_eyes5":"5222342265254478018","white_circle":"5224594150967507325",
    "star2":"5222399882240750952","star_eyes6":"5222188857612595265",
    "flower":"5222363860350037409","sparkle":"5222453522087309309",
    "check2":"5222165639019392756","lipstick":"5221943340102083807",
    "star3":"5224566929464783987","pill":"5222197095359869358",
    "star4":"5224363395259590390","star5":"5224619950836051740",
    "full_moon":"5224713967670162763","black_heart3":"5222339911612395277",
    "cat":"5222003546953642151","black_heart4":"5222406054108755252",
}
FALLBACKS = {"heart":"❤️","bow":"🎀","ring":"💍","cute":"🥰","star_eyes":"🤩",
    "white_heart":"🤍","moon":"🌙","crown":"👑","check":"✅","black_heart":"🖤",
    "cherry":"🍒","rose":"🌹","kiss":"😘","strawberry":"🍓","star":"⭐","butterfly":"🦋",
    "flower":"🌸","sparkle":"🌟","check2":"✅","lipstick":"💄","star3":"🌟","pill":"💊",
    "star4":"🌟","star5":"🌟","full_moon":"🌕","black_heart3":"🖤","cat":"🐱","black_heart4":"🖤"}

def ce(name, fallback=None):
    eid = CUSTOM_EMOJIS.get(name); fb = fallback or FALLBACKS.get(name, "✨")
    return f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb

def fancy(text):
    out = []
    for c in text:
        code = ord(c)
        if 'a' <= c <= 'z': out.append(chr(0x1D5EE + code - ord('a')))
        elif 'A' <= c <= 'Z': out.append(chr(0x1D5D4 + code - ord('A')))
        elif '0' <= c <= '9': out.append(chr(0x1D7EC + code - ord('0')))
        else: out.append(c)
    return ''.join(out)

def make_participate_button(gw_id):
    try:
        return InlineKeyboardButton(text="Participate", callback_data=f"gw_enter_{gw_id}",
                                    icon_custom_emoji_id="5222277290989218550")
    except Exception:
        return InlineKeyboardButton(text="🎁 Participate", callback_data=f"gw_enter_{gw_id}")

def make_btn(text, url=None, data=None, emoji_id=None):
    try:
        if url:
            return InlineKeyboardButton(text=text, url=url,
                                       icon_custom_emoji_id=emoji_id) if emoji_id \
                else InlineKeyboardButton(text=text, url=url)
        return InlineKeyboardButton(text=text, callback_data=data,
                                    icon_custom_emoji_id=emoji_id) if emoji_id \
            else InlineKeyboardButton(text=text, callback_data=data)
    except Exception:
        return InlineKeyboardButton(text=f"🎁 {text}" if emoji_id else text,
                                    url=url, callback_data=data if not url else None)

# ═════════════════════════════════════════════════════════════════════════
# LEVEL SYSTEM (message-based)
# ═════════════════════════════════════════════════════════════════════════
LEVELS = [
    (0,     "NOVICE"),
    (100,   "ACTIVE"),
    (500,   "PRO"),
    (1000,  "ELITE"),
    (2500,  "LEGEND"),
    (5000,  "MYTHIC"),
    (10000, "IMMORTAL"),
]

def get_level_info(msg_count: int) -> dict:
    cur_idx = 0
    for i, (threshold, name) in enumerate(LEVELS):
        if msg_count >= threshold:
            cur_idx = i
        else:
            break
    next_thresh = LEVELS[cur_idx + 1][0] if cur_idx + 1 < len(LEVELS) else None
    if next_thresh:
        span = next_thresh - LEVELS[cur_idx][0]
        progress = (msg_count - LEVELS[cur_idx][0]) / span if span > 0 else 1.0
        progress = min(1.0, max(0.0, progress))
        progress_text = f"{msg_count} / {next_thresh}"
    else:
        progress = 1.0
        progress_text = f"{msg_count} · MAX"
    return {
        "number": cur_idx + 1,
        "name": LEVELS[cur_idx][1],
        "progress_ratio": progress,
        "progress_text": progress_text,
        "next_threshold": next_thresh,
    }

# ═════════════════════════════════════════════════════════════════════════
# ROLE-BASED CARD TIERS (3 tiers from HTML design)
# ═════════════════════════════════════════════════════════════════════════
TIER_STYLES = {
    "member": {
        "accent": (180, 128, 255),
        "accent_strong": (139, 61, 255),
        "bg_top": (11, 9, 18),
        "bg_bot": (7, 7, 9),
        "border": (180, 128, 255),
        "chip_text": "TIER 1",
        "role_label": "★ MEMBER",
        "role_name": "MEMBER",
    },
    "admin": {
        "accent": (184, 220, 255),
        "accent_strong": (139, 61, 255),
        "bg_top": (14, 11, 26),
        "bg_bot": (7, 7, 10),
        "border": (184, 220, 255),
        "chip_text": "TIER 2",
        "role_label": "🛡 ADMIN",
        "role_name": "ADMIN",
    },
    "owner": {
        "accent": (243, 227, 184),
        "accent_strong": (216, 180, 90),
        "bg_top": (19, 11, 32),
        "bg_bot": (7, 6, 10),
        "border": (243, 227, 184),
        "chip_text": "MAX",
        "role_label": "👑 OWNER",
        "role_name": "OWNER",
    },
}

# ═════════════════════════════════════════════════════════════════════════
class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    telegram_id = Column(BigInteger, unique=True, index=True, nullable=False)
    username = Column(String(64))
    first_name = Column(String(128))
    created_at = Column(DateTime, default=datetime.utcnow)

class Group(Base):
    __tablename__ = "groups"
    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, unique=True, index=True, nullable=False)
    title = Column(String(256))
    welcome_on = Column(Boolean, default=True)
    leave_on = Column(Boolean, default=True)
    welcome_text = Column(Text)
    leave_text = Column(Text)
    welcome_button_text = Column(String(128))
    welcome_button_url = Column(String(512))
    warn_limit = Column(Integer, default=3)
    warn_action = Column(String(32), default="kick")
    created_at = Column(DateTime, default=datetime.utcnow)

class Settings(Base):
    __tablename__ = "settings"
    key = Column(String(64), primary_key=True)
    value = Column(Text)

class BotConfig(Base):
    __tablename__ = "bot_configs"
    id = Column(Integer, primary_key=True)
    bot_token = Column(String(128), unique=True, nullable=False)
    bot_username = Column(String(64))
    bot_name = Column(String(128))
    is_active = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class UserCard(Base):
    __tablename__ = "user_cards"
    id = Column(Integer, primary_key=True)
    telegram_id = Column(BigInteger, unique=True, index=True, nullable=False)
    bio = Column(Text)
    r_status = Column(String(128))
    ac_status = Column(String(16), default="ONLINE")
    avatar_url = Column(String(512))
    avatar_file_id = Column(String(256))
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class MessageCount(Base):
    __tablename__ = "message_counts"
    __table_args__ = (UniqueConstraint("group_chat_id","user_id",name="uq_mc"),)
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    count = Column(Integer, default=0)

class ForceJoinChannel(Base):
    __tablename__ = "force_join"
    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, unique=True, nullable=False)
    title = Column(String(256))
    username = Column(String(64))

class GroupForceJoin(Base):
    __tablename__ = "group_force_join"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True, nullable=False)
    channel_chat_id = Column(BigInteger, nullable=False)
    channel_username = Column(String(64))

class Giveaway(Base):
    __tablename__ = "giveaways"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    title = Column(String(256))
    description = Column(Text)
    prize = Column(Text)
    host_username = Column(String(128))
    rules = Column(Text)
    required_referrals = Column(Integer, default=3)
    is_active = Column(Boolean, default=True)
    winner_username = Column(String(128))
    created_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime)

class Participant(Base):
    __tablename__ = "participants"
    __table_args__ = (UniqueConstraint("giveaway_id","user_id",name="uq_gp"),)
    id = Column(Integer, primary_key=True)
    giveaway_id = Column(Integer, ForeignKey("giveaways.id"), index=True)
    user_id = Column(BigInteger, index=True)
    referral_count = Column(Integer, default=0)
    entered_at = Column(DateTime, default=datetime.utcnow)

class Referral(Base):
    __tablename__ = "referrals"
    id = Column(Integer, primary_key=True)
    giveaway_id = Column(Integer, ForeignKey("giveaways.id"), index=True)
    referrer_id = Column(BigInteger, index=True)
    referred_id = Column(BigInteger, index=True)
    verified = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Winner(Base):
    __tablename__ = "winners"
    id = Column(Integer, primary_key=True)
    giveaway_id = Column(Integer, ForeignKey("giveaways.id"), index=True)
    user_id = Column(BigInteger)
    is_random = Column(Boolean, default=True)
    selected_at = Column(DateTime, default=datetime.utcnow)

class Warning(Base):
    __tablename__ = "warnings"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

class ModLog(Base):
    __tablename__ = "mod_logs"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    admin_id = Column(BigInteger)
    target_id = Column(BigInteger)
    action = Column(String(64))
    reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

engine = create_async_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with engine.begin() as conn:
        for ddl in (
            "ALTER TABLE giveaways ADD COLUMN description TEXT",
            "ALTER TABLE giveaways ADD COLUMN host_username VARCHAR(128)",
            "ALTER TABLE giveaways ADD COLUMN rules TEXT",
            "ALTER TABLE groups ADD COLUMN welcome_button_text VARCHAR(128)",
            "ALTER TABLE groups ADD COLUMN welcome_button_url VARCHAR(512)",
        ):
            try: await conn.execute(sql_text(ddl))
            except Exception: pass

# ═════════════════════════════════════════════════════════════════════════
async def get_setting(key, default=None):
    async with SessionLocal() as s:
        row = (await s.execute(select(Settings).where(Settings.key == key))).scalar_one_or_none()
        return row.value if row else default

async def set_setting(key, value):
    async with SessionLocal() as s:
        row = (await s.execute(select(Settings).where(Settings.key == key))).scalar_one_or_none()
        if row: row.value = value
        else: s.add(Settings(key=key, value=value))
        await s.commit()

async def get_active_bot_token():
    async with SessionLocal() as s:
        cfg = (await s.execute(select(BotConfig).where(BotConfig.is_active == True).limit(1))).scalar_one_or_none()
        if cfg and cfg.bot_token: return cfg.bot_token
    return BOT_TOKEN_ENV

def render_template(tpl, member=None, chat=None, count=0):
    mention = member.mention_html() if member else ""
    fname = html.escape(member.first_name or "") if member else ""
    uname = f"@{member.username}" if (member and member.username) else "—"
    cname = html.escape(chat.title or "") if chat else ""
    return (tpl.replace("{mention}", mention).replace("{first_name}", fname)
               .replace("{username}", uname).replace("{chat_name}", cname)
               .replace("{member_count}", str(count)))

DURATION_RE = re.compile(r"^(\d+)([smhd])$")
def parse_duration(text):
    if not text: return 0
    m = DURATION_RE.match(text.strip().lower())
    if not m: return 0
    return int(m.group(1)) * {"s":1,"m":60,"h":3600,"d":86400}[m.group(2)]

async def is_admin(message, user_id=None):
    uid = user_id or message.from_user.id
    try:
        m = await message.bot.get_chat_member(message.chat.id, uid)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception: return False

async def bot_is_admin(message):
    me = await message.bot.get_me()
    try:
        m = await message.bot.get_chat_member(message.chat.id, me.id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception: return False

async def user_in_channel(bot, chat_id, user_id):
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return (m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR), True)
    except Exception:
        return (True, False)

async def get_user_role(bot, user_id, chat_id=None):
    """Return 'owner' | 'admin' | 'member'."""
    if user_id == OWNER_ID:
        return "owner"
    if chat_id:
        try:
            m = await bot.get_chat_member(chat_id, user_id)
            if m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
                return "admin"
        except Exception:
            pass
    return "member"

async def get_user_messages(user_id: int, chat_id: int | None = None) -> int:
    """If chat_id given: count in that group. Else: sum across all groups."""
    async with SessionLocal() as s:
        if chat_id:
            row = (await s.execute(
                select(MessageCount.count).where(
                    MessageCount.user_id == user_id,
                    MessageCount.group_chat_id == chat_id,
                )
            )).scalar_one_or_none()
            return row or 0
        return (await s.execute(
            select(func.coalesce(func.sum(MessageCount.count), 0))
            .where(MessageCount.user_id == user_id)
        )).scalar() or 0

DEFAULT_WELCOME = (
    f"{ce('crown')} <b>Welcome to {{chat_name}}</b> {ce('crown')}\n\n"
    f"{ce('star_eyes')} {{mention}} just joined us! {ce('star_eyes')}\n\n"
    f"{ce('ring')} <b>Name:</b> {{first_name}}\n"
    f"{ce('heart')} <b>Username:</b> {{username}}\n"
    f"{ce('sparkle')} <b>Member #</b>{{member_count}}\n\n"
    f"{ce('flower')} Tap below to start the bot in PM!\n"
    f"{ce('crown')} <b>Enjoy your stay!</b> {ce('crown')}"
)
DEFAULT_LEAVE = (
    f"{ce('white_heart')} <b>{{first_name}}</b> left the group.\n"
    f"{ce('rose')} We'll miss you — members: {{member_count}}"
)
DEFAULT_WELCOME_BTN = "Check Active Giveaway"

# ═════════════════════════════════════════════════════════════════════════
# CARD RENDERING (PIL) — 3 tiers × level-aware
# ═════════════════════════════════════════════════════════════════════════
def get_font(size, bold=False):
    from PIL import ImageFont
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf" if bold else "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except Exception: continue
    try: return ImageFont.load_default(size=size)
    except Exception: return ImageFont.load_default()

def generate_card_png(username, bio, avatar_bytes, ac_status, r_status,
                      level_info, msg_count, tier="member"):
    """Tier-aware premium card (1200×320 PNG)."""
    from PIL import Image, ImageDraw, ImageFilter
    W, H = 1200, 320
    style = TIER_STYLES[tier]
    accent = style["accent"]
    accent_strong = style["accent_strong"]
    border_col = style["border"]

    # ── Base gradient ──
    img = Image.new("RGBA", (W, H), (7, 7, 9, 255))
    draw = ImageDraw.Draw(img)
    bg_top, bg_bot = style["bg_top"], style["bg_bot"]
    for y in range(H):
        t = y / H
        r = int(bg_top[0] + (bg_bot[0] - bg_top[0]) * t)
        g = int(bg_top[1] + (bg_bot[1] - bg_top[1]) * t)
        b = int(bg_top[2] + (bg_bot[2] - bg_top[2]) * t)
        draw.line([(0, y), (W, y)], fill=(r, g, b, 255))

    # ── Glow orbs ──
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-80, 60, 280, 400), fill=(*accent_strong, 160))
    gd.ellipse((W-260, -80, W, 200), fill=(*accent_strong, 110))
    gd.ellipse((W-500, H-150, W-100, H+150), fill=(*accent, 70))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
    img = Image.alpha_composite(img, glow)

    draw = ImageDraw.Draw(img)

    # ── Dot matrix ──
    for x in range(0, W, 26):
        for y in range(0, H, 26):
            draw.point((x, y), fill=(*accent, 28))

    # ── Border ──
    draw.rounded_rectangle((2, 2, W-2, H-2), radius=22,
                           outline=(*border_col, 230), width=3)

    # ── Top hairline sheen ──
    for x in range(int(W*0.08), int(W*0.92)):
        alpha = int(220 * (1 - abs((x - W/2) / (W/2))))
        draw.point((x, 4), fill=(255, 255, 255, alpha))

    # ── Avatar ──
    av_size = 135
    av_x, av_y = 55, (H - av_size) // 2 - 5

    ring_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rgd = ImageDraw.Draw(ring_glow)
    rgd.ellipse((av_x-16, av_y-16, av_x+av_size+16, av_y+av_size+16),
                outline=(*accent_strong, 210), width=20)
    ring_glow = ring_glow.filter(ImageFilter.GaussianBlur(radius=12))
    img = Image.alpha_composite(img, ring_glow)
    draw = ImageDraw.Draw(img)

    draw.ellipse((av_x-6, av_y-6, av_x+av_size+6, av_y+av_size+6),
                 outline=(255, 255, 255), width=3)
    draw.ellipse((av_x-3, av_y-3, av_x+av_size+3, av_y+av_size+3),
                 outline=accent, width=3)

    if avatar_bytes:
        try:
            av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((av_size, av_size), Image.LANCZOS)
            mask = Image.new("L", (av_size, av_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, av_size, av_size), fill=255)
            img.paste(av, (av_x, av_y), mask)
        except Exception: pass

    # ── Tier chip on avatar ──
    chip_text = style["chip_text"]
    f_chip = get_font(11, True)
    cbbox = draw.textbbox((0, 0), chip_text, font=f_chip)
    ctw = cbbox[2] - cbbox[0] + 22
    ch = 22
    cx = av_x + (av_size - ctw) // 2
    cy = av_y + av_size - 8
    draw.rounded_rectangle((cx, cy, cx+ctw, cy+ch), radius=11,
                           fill=(11, 10, 18, 255), outline=(*border_col, 230), width=2)
    draw.text((cx + 11, cy + 4), chip_text, fill=border_col, font=f_chip)

    # ── Tier caption (top) ──
    tx = av_x + av_size + 45
    f_cap = get_font(11, True)
    draw.text((tx, 26), style["role_label"], fill=(*accent, 220), font=f_cap)

    # ── Username ──
    f_name = get_font(38, True)
    draw.text((tx, 55), username[:22], fill=(255, 255, 255), font=f_name)

    # ── Bio ──
    f_bio = get_font(15)
    draw.text((tx, 110), (bio or "No bio set")[:52], fill=(180, 178, 196), font=f_bio)

    # ── Status pills ──
    pill_y = 158
    pill_h = 28
    f_pill = get_font(11, True)
    ac_colors = {"ONLINE": (34, 197, 94), "IDLE": (234, 179, 8), "OFFLINE": (113, 113, 122)}
    ac_col = ac_colors.get(ac_status, ac_colors["ONLINE"])

    ac_text = f"AC-STATUS: {ac_status}"
    abbox = draw.textbbox((0, 0), ac_text, font=f_pill)
    apw = abbox[2] - abbox[0] + 42
    draw.rounded_rectangle((tx, pill_y, tx+apw, pill_y+pill_h), radius=14,
                           fill=(255, 255, 255, 15), outline=(255, 255, 255, 45), width=1)
    draw.ellipse((tx+10, pill_y+10, tx+18, pill_y+18), fill=ac_col)
    draw.text((tx+26, pill_y+7), ac_text, fill=(255, 255, 255), font=f_pill)

    r_text = f"★ {r_status}" if r_status else style["role_name"]
    rbbox = draw.textbbox((0, 0), r_text, font=f_pill)
    rpw = rbbox[2] - rbbox[0] + 32
    rx = tx + apw + 12
    draw.rounded_rectangle((rx, pill_y, rx+rpw, pill_y+pill_h), radius=14,
                           fill=(*accent, 70), outline=(*border_col, 220), width=1)
    draw.text((rx+16, pill_y+7), r_text, fill=(255, 255, 255), font=f_pill)

    # ── Stat boxes (right) ──
    box_w, box_h = 165, 118
    box_y = 60
    f_label = get_font(10, True)
    f_val = get_font(28, True)
    f_sub = get_font(11)

    # Level box
    lx = W - box_w * 2 - 60
    draw.rounded_rectangle((lx, box_y, lx+box_w, box_y+box_h), radius=14,
                           fill=(18, 16, 26, 225), outline=(*border_col, 65), width=1)
    draw.text((lx+14, box_y+12), "LEVEL", fill=accent, font=f_label)
    draw.text((lx+box_w-52, box_y+12), f"{int(level_info['progress_ratio']*100)}%",
              fill=(180, 178, 196), font=f_sub)
    draw.text((lx+14, box_y+32), f"LVL {level_info['number']}",
              fill=(255, 255, 255), font=f_val)
    draw.text((lx+14, box_y+66), level_info["name"],
              fill=accent, font=f_sub)
    pb_x = lx + 14
    pb_y = box_y + box_h - 18
    pb_w = box_w - 28
    pb_h = 8
    draw.rounded_rectangle((pb_x, pb_y, pb_x+pb_w, pb_y+pb_h), radius=4,
                           fill=(255, 255, 255, 25))
    fw = int(pb_w * level_info["progress_ratio"])
    if fw > 0:
        draw.rounded_rectangle((pb_x, pb_y, pb_x+fw, pb_y+pb_h), radius=4, fill=accent)

    # Messages box
    mx = W - box_w - 30
    draw.rounded_rectangle((mx, box_y, mx+box_w, box_y+box_h), radius=14,
                           fill=(18, 16, 26, 225), outline=(*border_col, 65), width=1)
    draw.text((mx+14, box_y+12), "MESSAGES", fill=accent, font=f_label)
    draw.text((mx+14, box_y+34), f"{msg_count:,}", fill=(255, 255, 255), font=f_val)
    draw.text((mx+14, box_y+80), "Sent in this group", fill=(113, 113, 122), font=f_sub)

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()

# ═════════════════════════════════════════════════════════════════════════
router = Router()

class GiveawayFlow(StatesGroup):
    waiting_title = State()
    waiting_description = State()
    waiting_prize = State()
    waiting_host = State()
    waiting_rules = State()

async def _intercept_cancel(message, state):
    if not (message.text and message.text.startswith("/")): return False
    if (message.text or "").strip().lower().startswith("/cancel"):
        await state.clear()
        await message.answer(f"{ce('check')} Cancelled.")
        return True
    await message.answer(f"{ce('star')} You're in a flow. Send response or /cancel.")
    return True

async def ensure_avatar(bot, user_id):
    async with SessionLocal() as s:
        card = (await s.execute(select(UserCard).where(UserCard.telegram_id == user_id))).scalar_one_or_none()
        if not card:
            card = UserCard(telegram_id=user_id); s.add(card); await s.flush()
        if not card.avatar_file_id and not card.avatar_url:
            try:
                photos = await bot.get_user_profile_photos(user_id, limit=1)
                if photos and photos.total_count > 0:
                    card.avatar_file_id = photos.photos[0][-1].file_id
            except Exception: pass
        await s.commit()
        return card.avatar_file_id, card.avatar_url

async def fetch_file_bytes(bot, file_id):
    try:
        f = await bot.get_file(file_id); buf = io.BytesIO()
        await bot.download_file(f.file_path, buf)
        return buf.getvalue()
    except Exception: return None

async def send_welcome(bot, chat, grp, user, count):
    tpl = grp.welcome_text or DEFAULT_WELCOME
    text = render_template(tpl, member=user, chat=chat, count=count)
    me = await bot.get_me()
    btn_text = grp.welcome_button_text or DEFAULT_WELCOME_BTN
    btn_url = grp.welcome_button_url or f"https://t.me/{me.username}?start=active_gw"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [make_btn(btn_text, url=btn_url, emoji_id="5222277290989218550")],
        [make_btn("Set Your Card", url=f"https://t.me/{me.username}?start=setcard", emoji_id="5224365980829905130")],
    ])
    try: await bot.send_message(chat.id, text, reply_markup=kb)
    except Exception: pass

# ─── /start ────────────────────────────────────────────────────────────────
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    args = command.args or ""
    me = await message.bot.get_me()

    if args == "active_gw":
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                  .order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
            if not gw:
                return await message.answer(f"{ce('star')} <b>No active giveaway</b>\n\n{ce('flower')} Stay tuned!")
            kb = InlineKeyboardMarkup(inline_keyboard=[[make_participate_button(gw.id)]])
            text = (f"{ce('crown')} <b>{html.escape(gw.title or '')}</b> {ce('crown')}\n\n"
                    f"{html.escape(gw.description or '')}\n\n"
                    f"{ce('ring')} <b>Prize:</b> {html.escape(gw.prize or '')}\n"
                    f"{ce('star')} <b>Host:</b> {html.escape(gw.host_username or '')}\n"
                    f"{ce('sparkle')} <b>Min refs:</b> {gw.required_referrals}\n\n"
                    f"{ce('flower')} <b>Rules:</b>\n{html.escape(gw.rules or '')}\n\n"
                    f"{ce('star_eyes')} Tap <b>Participate</b>!")
            return await message.answer(text, reply_markup=kb)

    if args == "setcard":
        return await message.answer(
            f"{ce('crown')} <b>Configure Profile Card</b> {ce('crown')}\n\n"
            f"{ce('heart')} <code>/setcard bio &lt;text&gt;</code>\n"
            f"{ce('star')} <code>/setcard status &lt;text&gt;</code> — R-Status\n"
            f"{ce('sparkle')} <code>/setcard ac &lt;ONLINE|OFFLINE|IDLE&gt;</code>\n"
            f"{ce('lipstick')} <code>/setcard avatar &lt;url&gt;</code>\n\n"
            f"{ce('check2')} <code>/card</code> — view your card (works in group!)"
        )

    if args == "showref":
        async with SessionLocal() as s:
            giveaways = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                          .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
            if not giveaways: return await message.answer(f"{ce('star')} No active giveaways.")
            text = f"{ce('star')} <b>Your Referral Links</b>\n\n"
            for g in giveaways:
                refs = (await s.execute(select(func.count(Referral.id)).where(
                    Referral.giveaway_id == g.id, Referral.referrer_id == message.from_user.id,
                ))).scalar() or 0
                link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
                text += (f"{ce('crown')} <b>#{g.id} {html.escape(g.title or '')}</b>\n"
                         f"  {ce('sparkle')} {refs}/{g.required_referrals}\n"
                         f"  <code>{link}</code>\n\n")
            return await message.answer(text)

    ref_result = None
    async with SessionLocal() as s:
        existing = (await s.execute(select(User).where(User.telegram_id == message.from_user.id))).scalar_one_or_none()
        is_new = existing is None
        if is_new:
            s.add(User(telegram_id=message.from_user.id, username=message.from_user.username, first_name=message.from_user.first_name))
        else:
            existing.username = message.from_user.username
            existing.first_name = message.from_user.first_name
        if args.startswith("ref_") and is_new:
            parts = args.split("_")
            if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                rid, gid = int(parts[1]), int(parts[2])
                if rid != message.from_user.id:
                    gw = (await s.execute(select(Giveaway).where(Giveaway.id == gid, Giveaway.is_active == True))).scalar_one_or_none()
                    if gw:
                        dup = (await s.execute(select(Referral).where(Referral.giveaway_id == gid, Referral.referred_id == message.from_user.id))).scalar_one_or_none()
                        if not dup:
                            s.add(Referral(giveaway_id=gid, referrer_id=rid, referred_id=message.from_user.id, verified=True))
                            ref_result = (rid, gid, gw.title, gw.required_referrals)
        await s.commit()

    text = (f"{ce('crown')} <b>Welcome to Premium Bot</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} Giveaways · Group Management · Profile Cards\n")
    if ref_result:
        rid, gid, title, req = ref_result
        text += (f"\n{ce('flower')} Referral for <b>{html.escape(title)}</b> (#{gid}).\n"
                 f"{ce('star')} Need <b>{req} referrals</b>.\n{ce('cat')} Use /myref.")
    if message.from_user.id == OWNER_ID:
        text += f"\n\n{ce('ring')} <b>Owner:</b> /panel"
    await message.answer(text)

# ─── /help ────────────────────────────────────────────────────────────────
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(
            f"{ce('crown')} <b>Group Commands</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} <b>Giveaway</b>\n/ngst · /glist · /setmm · /rwin\n\n"
            f"{ce('star')} <b>Management</b>\n/promote · /demote · /stag · /admins\n\n"
            f"{ce('heart')} <b>Moderation</b>\n/ban · /unban · /kick · /dban · /mute · /unmute\n"
            f"/warn · /warnings · /resetwarns · /warnlimit · /pin · /unpin · /del\n\n"
            f"{ce('crown')} <b>Profile</b>\n/card — view your premium card\n/setcard — configure (PM only)"
        )
    else:
        await message.answer(
            f"{ce('star')} <b>PM Commands</b>\n\n"
            f"{ce('heart')} /myref — referral links\n"
            f"{ce('crown')} /setcard — profile card setup\n"
            f"{ce('sparkle')} /card — view your card"
        )

# ─── /setcard (PM only) ────────────────────────────────────────────────────
@router.message(Command("setcard"))
async def cmd_setcard(message: Message, command: CommandObject):
    if message.chat.type != "private":
        return await message.answer(f"{ce('check')} Use <code>/setcard</code> in PM.")
    args = (command.args or "").strip()
    uid = message.from_user.id

    if not args:
        async with SessionLocal() as s:
            card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()
        bio = (card.bio if card else None) or "—"
        r_status = (card.r_status if card else None) or "—"
        ac_status = (card.ac_status if card else None) or "ONLINE"
        avatar = (card.avatar_url if card else None) or "Telegram default"
        total_msgs = await get_user_messages(uid, None)
        lvl = get_level_info(total_msgs)
        tier = "owner" if uid == OWNER_ID else "member"
        role_display = TIER_STYLES[tier]["role_name"]
        return await message.answer(
            f"{ce('crown')} <b>Your Card Settings</b> {ce('crown')}\n\n"
            f"{ce('heart')} <b>Bio:</b> {html.escape(bio)}\n"
            f"{ce('star')} <b>R-Status:</b> {html.escape(r_status)}\n"
            f"{ce('sparkle')} <b>AC-Status:</b> {html.escape(ac_status)}\n"
            f"{ce('lipstick')} <b>Avatar:</b> {html.escape(avatar[:50])}\n\n"
            f"{ce('crown')} <b>Tier:</b> {role_display}\n"
            f"{ce('star2')} <b>Level:</b> LVL {lvl['number']} {lvl['name']}\n"
            f"{ce('sparkle')} <b>Messages:</b> {total_msgs} · {lvl['progress_text']}\n\n"
            f"{ce('star')} <b>Set with:</b>\n"
            f"<code>/setcard bio &lt;text&gt;</code>\n"
            f"<code>/setcard status &lt;text&gt;</code>\n"
            f"<code>/setcard ac &lt;ONLINE|OFFLINE|IDLE&gt;</code>\n"
            f"<code>/setcard avatar &lt;url&gt;</code>\n\n"
            f"{ce('check2')} View: <code>/card</code>"
        )

    parts = args.split(maxsplit=1)
    sub = parts[0].lower()
    val = parts[1].strip() if len(parts) > 1 else ""

    async with SessionLocal() as s:
        card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()
        if not card:
            card = UserCard(telegram_id=uid); s.add(card)
        if sub == "bio":
            card.bio = val[:500]; await s.commit()
            return await message.answer(f"{ce('check')} Bio updated.")
        if sub == "status":
            card.r_status = val[:128]; await s.commit()
            return await message.answer(f"{ce('check')} R-Status: <b>{html.escape(val[:128])}</b>")
        if sub == "ac":
            v = val.upper()
            if v not in ("ONLINE", "OFFLINE", "IDLE"):
                return await message.answer(f"{ce('check')} Must be ONLINE/OFFLINE/IDLE.")
            card.ac_status = v; await s.commit()
            return await message.answer(f"{ce('check')} AC-Status: <b>{v}</b>")
        if sub == "avatar":
            if val and not val.startswith(("http://", "https://")):
                return await message.answer(f"{ce('check')} URL must start with http/https.")
            card.avatar_url = val or None; await s.commit()
            return await message.answer(f"{ce('check')} Avatar URL updated.")
        await message.answer(f"{ce('check')} Unknown field. Try: bio | status | ac | avatar")

# ─── /card — role-based premium card (works in group + PM) ─────────────────
@router.message(Command("card"))
async def cmd_card(message: Message):
    uid = message.from_user.id
    await ensure_avatar(message.bot, uid)

    chat_id = message.chat.id if message.chat.type in ("group", "supergroup") else None
    tier = await get_user_role(message.bot, uid, chat_id)

    async with SessionLocal() as s:
        card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()

    msg_count = await get_user_messages(uid, chat_id)
    lvl = get_level_info(msg_count)

    username = f"@{message.from_user.username}" if message.from_user.username \
        else (message.from_user.first_name or "User")
    bio = (card.bio if card else None) or "No bio set"
    ac_status = (card.ac_status if card else None) or "ONLINE"
    custom_r = (card.r_status if card else None)
    # Role default if user hasn't set custom
    r_status = custom_r if custom_r else TIER_STYLES[tier]["role_name"]

    avatar_bytes = None
    if card:
        if card.avatar_url:
            try:
                import aiohttp
                async with aiohttp.ClientSession() as sess:
                    async with sess.get(card.avatar_url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                        if r.status == 200: avatar_bytes = await r.read()
            except Exception: pass
        elif card.avatar_file_id:
            avatar_bytes = await fetch_file_bytes(message.bot, card.avatar_file_id)

    try:
        png = generate_card_png(username, bio, avatar_bytes, ac_status, r_status,
                                lvl, msg_count, tier=tier)
        style = TIER_STYLES[tier]
        caption = (f"{ce('crown')} <b>{html.escape(username)}</b> · "
                   f"<b>{style['role_name']}</b>\n"
                   f"{ce('star')} {msg_count} messages · "
                   f"LVL {lvl['number']} {lvl['name']}")
        await message.answer_photo(
            BufferedInputFile(png, filename=f"card_{uid}.png"),
            caption=caption,
        )
    except Exception as e:
        await message.answer(f"{ce('check')} Card failed: <code>{html.escape(str(e))}</code>")

# ─── /panel ────────────────────────────────────────────────────────────────
@router.message(Command("panel"))
async def cmd_panel(message: Message):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    async with SessionLocal() as s:
        u = (await s.execute(select(func.count(User.id)))).scalar() or 0
        g = (await s.execute(select(func.count(Group.id)))).scalar() or 0
        gw = (await s.execute(select(func.count(Giveaway.id)).where(Giveaway.is_active == True))).scalar() or 0
        p = (await s.execute(select(func.count(Participant.id)))).scalar() or 0
        fj = (await s.execute(select(func.count(ForceJoinChannel.id)))).scalar() or 0
        mc = (await s.execute(select(func.coalesce(func.sum(MessageCount.count), 0)))).scalar() or 0
    await message.answer(
        f"{ce('crown')} <b>Owner Panel</b> {ce('crown')}\n\n"
        f"{ce('sparkle')} Users: <b>{u}</b> · Groups: <b>{g}</b>\n"
        f"{ce('star')} Active: <b>{gw}</b> · Participants: <b>{p}</b>\n"
        f"{ce('heart')} Total messages: <b>{mc}</b>\n"
        f"{ce('crown')} Force-Join channels: <b>{fj}</b>\n\n"
        f"{ce('ring')} <b>Giveaway (in group)</b>\n/ngst · /glist · /setmm · /rwin\n"
        f"{ce('star')} <b>Owner DM</b>\n/setwin @username\n\n"
        f"{ce('heart')} <b>Welcome</b>\n"
        f"/setwelcome &lt;chat_id&gt; · /welcome · /resetwelcome · /welcomeon|off\n"
        f"/swmsj &lt;text&gt; | &lt;url&gt; · /rwmsj\n\n"
        f"{ce('white_heart')} <b>Leave</b>\n"
        f"/setleave &lt;chat_id&gt; · /leave · /resetleave · /leaveon|off\n\n"
        f"{ce('crown')} <b>Force-Join</b>\n"
        f"/setchannel &lt;@channel|chat_id&gt; · /addforcejoin\n"
        f"/removeforcejoin · /listforcejoin · /forcejoinon|off"
    )

# ─── Force-Join ────────────────────────────────────────────────────────────
@router.message(Command("setchannel"))
async def cmd_setchannel(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Force-Join Channel</b>\n\n"
            f"{ce('heart')} <code>/setchannel @channelname</code>\n"
            f"{ce('check')} Bot must be <b>admin</b> in the channel."
        )
    try:
        chat = await message.bot.get_chat(args if args.startswith("@") else int(args))
    except Exception as e:
        return await message.answer(
            f"{ce('check')} Cannot access: <code>{html.escape(str(e))}</code>"
        )
    async with SessionLocal() as s:
        exists = (await s.execute(select(ForceJoinChannel).where(ForceJoinChannel.chat_id == chat.id))).scalar_one_or_none()
        if exists:
            return await message.answer(f"{ce('check')} Already added: <b>{html.escape(chat.title or '')}</b>")
        s.add(ForceJoinChannel(chat_id=chat.id, title=chat.title or str(chat.id),
                               username=chat.username and f"@{chat.username}"))
        await s.commit()
    await message.answer(
        f"{ce('check')} Force-Join channel: <b>{html.escape(chat.title or str(chat.id))}</b>\n"
        f"{ce('heart')} Enable: <code>/forcejoinon</code> (in group)"
    )

@router.message(Command("addforcejoin"))
async def cmd_addforcejoin(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args:
        return await message.answer(f"{ce('star')} <code>/addforcejoin &lt;@username|chat_id&gt;</code>")
    try:
        chat = await message.bot.get_chat(args if args.startswith("@") else int(args))
    except Exception as e:
        return await message.answer(f"{ce('check')} Cannot access: <code>{html.escape(str(e))}</code>")
    async with SessionLocal() as s:
        exists = (await s.execute(select(ForceJoinChannel).where(ForceJoinChannel.chat_id == chat.id))).scalar_one_or_none()
        if exists: return await message.answer(f"{ce('check')} Already added.")
        s.add(ForceJoinChannel(chat_id=chat.id, title=chat.title or str(chat.id),
                               username=chat.username and f"@{chat.username}"))
        await s.commit()
    await message.answer(f"{ce('check')} Added <b>{html.escape(chat.title or '')}</b>.")

@router.message(Command("removeforcejoin"))
async def cmd_removefj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer(f"{ce('star')} <code>/removeforcejoin &lt;chat_id&gt;</code>")
    async with SessionLocal() as s:
        await s.execute(delete(ForceJoinChannel).where(ForceJoinChannel.chat_id == int(args[0])))
        await s.commit()
    await message.answer(f"{ce('check')} Removed.")

@router.message(Command("listforcejoin"))
async def cmd_listfj(message: Message):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        rows = (await s.execute(select(ForceJoinChannel))).scalars().all()
    if not rows: return await message.answer(f"{ce('star')} Empty.")
    text = f"{ce('crown')} <b>Force-Join Channels</b> {ce('crown')}\n\n"
    for r in rows:
        text += f"• <b>{html.escape(r.title or '')}</b> (<code>{r.chat_id}</code>)\n"
    await message.answer(text)

@router.message(Command("forcejoinon"))
async def cmd_fjon(message: Message, command: CommandObject):
    await _fj_toggle(message, command, True)

@router.message(Command("forcejoinoff"))
async def cmd_fjoff(message: Message, command: CommandObject):
    await _fj_toggle(message, command, False)

async def _fj_toggle(message, command, on):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").split()
    if message.chat.type == "private":
        if not args: return await message.answer(f"{ce('star')} In PM provide group_id.")
        chat_id = int(args[0])
    else:
        chat_id = message.chat.id
    async with SessionLocal() as s:
        if on:
            chans = (await s.execute(select(ForceJoinChannel))).scalars().all()
            if not chans: return await message.answer(f"{ce('check')} Add channels first with /setchannel")
            existing = (await s.execute(select(GroupForceJoin).where(GroupForceJoin.group_chat_id == chat_id))).scalars().all()
            if not existing:
                for ch in chans:
                    s.add(GroupForceJoin(group_chat_id=chat_id, channel_chat_id=ch.chat_id,
                                         channel_username=ch.username))
        else:
            await s.execute(delete(GroupForceJoin).where(GroupForceJoin.group_chat_id == chat_id))
        await s.commit()
    await message.answer(f"{ce('check')} Force-Join {'enabled' if on else 'disabled'} for <code>{chat_id}</code>.")

# ─── /swmsj & /rwmsj ───────────────────────────────────────────────────────
@router.message(Command("swmsj"))
async def cmd_swmsj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Welcome Button</b>\n\n"
            f"<code>/swmsj &lt;text&gt; | &lt;url&gt;</code>\n"
            f"Example: <code>/swmsj Join Channel | https://t.me/mychannel</code>"
        )
    if "|" not in args:
        return await message.answer(f"{ce('check')} Format: <code>/swmsj &lt;text&gt; | &lt;url&gt;</code>")
    parts = args.split("|", 1)
    btn_text = parts[0].strip()[:120]
    btn_url = parts[1].strip()[:512]
    if not btn_text or not btn_url:
        return await message.answer(f"{ce('check')} Both text and URL required.")
    if not btn_url.startswith(("http://", "https://", "t.me/", "telegram.me/")):
        return await message.answer(f"{ce('check')} URL must start with http/https/t.me")
    if btn_url.startswith(("t.me/", "telegram.me/")):
        btn_url = "https://" + btn_url
    async with SessionLocal() as s:
        if message.chat.type in ("group", "supergroup"):
            grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        else:
            grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if not grp: return await message.answer(f"{ce('check')} No group found.")
        grp.welcome_button_text = btn_text
        grp.welcome_button_url = btn_url
        await s.commit()
    await message.answer(
        f"{ce('check')} <b>Welcome button saved</b>\n\n"
        f"{ce('heart')} Button: <b>{html.escape(btn_text)}</b>\n"
        f"{ce('star')} URL: <code>{html.escape(btn_url)}</code>"
    )

@router.message(Command("rwmsj"))
async def cmd_rwmsj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    async with SessionLocal() as s:
        if message.chat.type in ("group", "supergroup"):
            grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        else:
            grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp:
            grp.welcome_button_text = None
            grp.welcome_button_url = None
            await s.commit()
    await message.answer(f"{ce('check')} Welcome button removed.")

# ─── /ngst — posts to GROUP (not channel) ──────────────────────────────────
@router.message(Command("ngst"))
async def cmd_ngst(message: Message, state: FSMContext):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /ngst in group.")
    if not await is_admin(message):
        return await message.answer(f"{ce('check')} Admin only.")
    await state.clear()
    await state.update_data(group_chat_id=message.chat.id, admin_id=message.from_user.id)
    await state.set_state(GiveawayFlow.waiting_title)
    await message.answer(
        f"{ce('star')} <b>New Giveaway · 1/5 — Title</b>\n\n"
        f"{ce('sparkle')} Send title.\n\n/cancel to abort."
    )

@router.message(GiveawayFlow.waiting_title)
async def gw_title(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    title = (message.text or message.caption or "").strip()[:120]
    if not title: return await message.answer(f"{ce('check')} Title required.")
    await state.update_data(title=title); await state.set_state(GiveawayFlow.waiting_description)
    await message.answer(f"{ce('star')} <b>2/5 — Description</b>\n\n{ce('flower')} Send description.\n\n/cancel")

@router.message(GiveawayFlow.waiting_description)
async def gw_desc(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    desc = (message.text or message.caption or "").strip()[:1000]
    if not desc: return await message.answer(f"{ce('check')} Required.")
    await state.update_data(description=desc); await state.set_state(GiveawayFlow.waiting_prize)
    await message.answer(f"{ce('ring')} <b>3/5 — Prize</b>\n\n{ce('crown')} How much worth?\nExample: <i>₹100 Redeem Code</i>\n\n/cancel")

@router.message(GiveawayFlow.waiting_prize)
async def gw_prize(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    prize = (message.text or message.caption or "").strip()[:256]
    if not prize: return await message.answer(f"{ce('check')} Required.")
    await state.update_data(prize=prize); await state.set_state(GiveawayFlow.waiting_host)
    await message.answer(f"{ce('crown')} <b>4/5 — Hosted by</b>\n\n{ce('star')} Send host username.\nExample: <i>@yourname</i>\n\n/cancel")

@router.message(GiveawayFlow.waiting_host)
async def gw_host(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    host = (message.text or message.caption or "").strip()[:128]
    if not host: return await message.answer(f"{ce('check')} Required.")
    if not host.startswith("@"): host = "@" + host
    await state.update_data(host=host); await state.set_state(GiveawayFlow.waiting_rules)
    await message.answer(f"{ce('star')} <b>5/5 — Rules</b>\n\n{ce('sparkle')} Send rules.\n\n/cancel")

@router.message(GiveawayFlow.waiting_rules)
async def gw_rules(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    rules = (message.text or message.caption or "").strip()[:1000] or "No specific rules."
    await state.clear()

    async with SessionLocal() as s:
        await s.execute(sql_text(
            "UPDATE giveaways SET is_active = 0 WHERE group_chat_id = :gid AND is_active = 1"
        ), {"gid": data["group_chat_id"]})
        gw = Giveaway(group_chat_id=data["group_chat_id"], title=data["title"],
                      description=data["description"], prize=data["prize"],
                      host_username=data["host"], rules=rules,
                      required_referrals=3, is_active=True)
        s.add(gw); await s.commit()
        gw_id = gw.id; gchat = data["group_chat_id"]

    kb = InlineKeyboardMarkup(inline_keyboard=[[make_participate_button(gw_id)]])
    text = (f"{ce('crown')} <b>{html.escape(data['title'])}</b> {ce('crown')}\n\n"
            f"{html.escape(data['description'])}\n\n"
            f"{ce('ring')} <b>Prize:</b> {html.escape(data['prize'])}\n"
            f"{ce('star')} <b>Hosted by:</b> {html.escape(data['host'])}\n"
            f"{ce('sparkle')} <b>Min refs:</b> 3\n\n"
            f"{ce('flower')} <b>Rules:</b>\n{html.escape(rules)}\n\n"
            f"{ce('star_eyes')} Tap <b>Participate</b>!")
    try:
        await message.bot.send_message(gchat, text, reply_markup=kb)
    except Exception as e:
        async with SessionLocal() as s:
            g = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one()
            g.is_active = False; await s.commit()
        return await message.answer(f"{ce('check')} Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Giveaway <b>#{gw_id}</b> posted!")

# ─── /glist, /setwin, /rwin, /setmm ────────────────────────────────────────
@router.message(Command("glist"))
async def cmd_glist(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /glist in group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gws = (await s.execute(select(Giveaway).where(Giveaway.group_chat_id == message.chat.id)
                                .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
    if not gws: return await message.answer(f"{ce('star')} No giveaways.")
    text = f"{ce('crown')} <b>Giveaways</b> {ce('crown')}\n\n"
    for g in gws:
        status = f"{ce('check2')} Active" if g.is_active else f"{ce('black_heart3')} Ended"
        text += (f"{ce('sparkle')} <b>#{g.id}</b> · {html.escape(g.title or '')}\n"
                 f"  {status} · {g.required_referrals} refs · {ce('ring')} {html.escape(g.prize or '')}\n")
        if g.winner_username: text += f"  {ce('crown')} Winner: @{g.winner_username}\n"
        text += "\n"
    await message.answer(text)

@router.message(Command("setwin"))
async def cmd_setwin(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    if message.chat.type != "private":
        try: await message.delete()
        except Exception: pass
        return
    args = (command.args or "").strip().split()
    if not args:
        return await message.answer(f"{ce('star')} <code>/setwin @username</code>")
    username = args[0].lstrip("@")
    if not username: return await message.answer(f"{ce('check')} Invalid.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                              .order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No active giveaway.")
        gw.winner_username = username; await s.commit()
        gw_id = gw.id; gw_title = gw.title; gw_prize = gw.prize
    await message.answer(
        f"{ce('check')} <b>Winner set</b>\n\n"
        f"{ce('sparkle')} #{gw_id} · {html.escape(gw_title or '')}\n"
        f"{ce('ring')} {html.escape(gw_prize or '')}\n"
        f"{ce('crown')} Winner: <b>@{html.escape(username)}</b>\n\n"
        f"{ce('heart')} Group admins can run /rwin in the group."
    )

@router.message(Command("rwin"))
async def cmd_rwin(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /rwin in group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(
            Giveaway.group_chat_id == message.chat.id,
            Giveaway.winner_username != None,
        ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw:
            return await message.answer(f"{ce('check')} No winner set. Owner must /setwin @user in DM.")
        username = gw.winner_username; title = gw.title or "Giveaway"
        prize = gw.prize or "Reward"; host = gw.host_username or "@admin"
    announcer = message.from_user.mention_html()
    text = (f"{ce('star_eyes')} <b>{fancy('WINNER WINNER')}</b> {ce('star_eyes')}\n\n"
            f"{ce('crown')} <b>Congratulations</b> @{html.escape(username)}!\n\n"
            f"{ce('sparkle')} <b>Giveaway:</b> {html.escape(title)}\n"
            f"{ce('ring')} <b>Prize:</b> {html.escape(prize)}\n"
            f"{ce('crown')} <b>Hosted by:</b> {html.escape(host)}\n"
            f"{ce('star')} <b>Announced by:</b> {announcer}\n\n"
            f"{ce('heart')} <b>DM {html.escape(host)} to claim your gift!</b>\n\n"
            f"{ce('check2')} Thanks to everyone!")
    await message.answer(text)

@router.message(Command("setmm"))
async def cmd_setmm(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /setmm in group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    args = (command.args or "").strip().split()
    if not args: return await message.answer(f"{ce('star')} <code>/setmm &lt;number&gt;</code>")
    try: new_count = int(args[0])
    except ValueError: return await message.answer(f"{ce('check')} Number required.")
    if new_count < 0: return await message.answer(f"{ce('check')} Must be ≥ 0.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(
            Giveaway.group_chat_id == message.chat.id, Giveaway.is_active == True,
        ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No active giveaway.")
        old = gw.required_referrals; gw.required_referrals = new_count
        await s.commit(); gw_id = gw.id
    await message.answer(f"{ce('check')} Min members: {old} → {new_count}\n{ce('sparkle')} Giveaway: #{gw_id}")

# ─── /promote /demote /stag /admins ────────────────────────────────────────
@router.message(Command("promote"))
async def cmd_promote(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply to a member.")
    t = message.reply_to_message.from_user
    if t.id in (message.bot.id, message.from_user.id): return await message.reply("❌ Can't.")
    try:
        await message.bot.promote_chat_member(
            chat_id=message.chat.id, user_id=t.id,
            can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=True,
            can_restrict_members=True, can_promote_members=True, can_change_info=True,
            can_invite_users=True, can_pin_messages=True)
    except Exception as e: return await message.reply(f"❌ <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('crown')} <b>Promoted to Admin</b>\n{ce('star')} {t.mention_html()}\n{ce('heart')} By {message.from_user.mention_html()}")

@router.message(Command("demote"))
async def cmd_demote(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply to admin.")
    t = message.reply_to_message.from_user
    if t.id == message.bot.id: return await message.reply("❌ Can't demote myself.")
    try:
        await message.bot.promote_chat_member(
            chat_id=message.chat.id, user_id=t.id,
            can_manage_chat=False, can_delete_messages=False, can_manage_video_chats=False,
            can_restrict_members=False, can_promote_members=False, can_change_info=False,
            can_invite_users=False, can_pin_messages=False)
    except Exception as e: return await message.reply(f"❌ <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} <b>Demoted</b>\n{ce('star')} {t.mention_html()}")

@router.message(Command("stag"))
async def cmd_stag(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply + /stag &lt;text&gt;")
    text = (command.args or "").strip()
    if not text: return await message.answer(f"{ce('star')} Text required.")
    await message.answer(f"{text}\n\n{message.reply_to_message.from_user.mention_html()}")

@router.message(Command("admins", "adminlist"))
async def cmd_admins(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    try: admins = await message.bot.get_chat_administrators(message.chat.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    text = f"{ce('crown')} <b>Group Admins</b> {ce('crown')}\n\n"
    for a in admins:
        role = ce('crown') if a.status == ChatMemberStatus.CREATOR else ce('star')
        text += f"{role} {a.user.mention_html()}\n"
    await message.reply(text)

# ─── Welcome/Leave ─────────────────────────────────────────────────────────
@router.my_chat_member()
async def on_bot(event: ChatMemberUpdated):
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == event.chat.id))).scalar_one_or_none()
        if not grp: s.add(Group(chat_id=event.chat.id, title=event.chat.title)); await s.commit()

@router.chat_member()
async def on_member(event: ChatMemberUpdated):
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == event.chat.id))).scalar_one_or_none()
        if not grp:
            grp = Group(chat_id=event.chat.id, title=event.chat.title); s.add(grp); await s.flush()
        old, new = event.old_chat_member.status, event.new_chat_member.status
        user = event.new_chat_member.user
        joined = old in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED) and new == ChatMemberStatus.MEMBER
        left = old == ChatMemberStatus.MEMBER and new in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED)
        if joined and grp.welcome_on:
            try: cnt = await event.bot.get_chat_member_count(event.chat.id)
            except Exception: cnt = 0
            await send_welcome(event.bot, event.chat, grp, user, cnt)
        elif left and grp.leave_on:
            tpl = grp.leave_text or DEFAULT_LEAVE
            try: cnt = await event.bot.get_chat_member_count(event.chat.id)
            except Exception: cnt = 0
            try: await event.bot.send_message(event.chat.id, render_template(tpl, member=user, chat=event.chat, count=cnt))
            except Exception: pass
        await s.commit()

# ─── Moderation ────────────────────────────────────────────────────────────
def _guard(func):
    async def wrapper(message: Message, *a, **kw):
        if message.chat.type not in ("group", "supergroup"): return
        if not await is_admin(message): return await message.reply(f"{ce('check')} Admin only.")
        if not await bot_is_admin(message): return await message.reply(f"{ce('check')} Need admin rights.")
        return await func(message, *a, **kw)
    return wrapper

def _need_reply(func):
    async def wrapper(message: Message, *a, **kw):
        if not message.reply_to_message: return await message.reply(f"{ce('check')} Reply required.")
        return await func(message, *a, **kw)
    return wrapper

def _muted(): return ChatPermissions(can_send_messages=False)
def _full():
    return ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True,
                          can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                          can_send_voice_notes=True, can_send_polls=True,
                          can_send_other_messages=True, can_add_web_page_previews=True)

@router.message(Command("ban"))
@_guard
@_need_reply
async def cmd_ban(message: Message, command: CommandObject):
    t = message.reply_to_message.from_user; r = command.args or None
    try: await message.bot.ban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    async with SessionLocal() as s:
        s.add(ModLog(group_chat_id=message.chat.id, admin_id=message.from_user.id, target_id=t.id, action="ban", reason=r)); await s.commit()
    await message.answer(f"{ce('check')} <b>Banned</b>\n{ce('star')} {t.mention_html()}\n{ce('crown')} {message.from_user.mention_html()}\n{ce('heart')} {r or '—'}")

@router.message(Command("unban"))
@_guard
async def cmd_unban(message: Message, command: CommandObject):
    args = (command.args or "").split()
    if not args and not message.reply_to_message: return await message.reply("Usage: /unban <id>")
    uid = int(args[0]) if args else message.reply_to_message.from_user.id
    try: await message.bot.unban_chat_member(message.chat.id, uid)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Unbanned.")

@router.message(Command("kick"))
@_guard
@_need_reply
async def cmd_kick(message: Message):
    t = message.reply_to_message.from_user
    try:
        await message.bot.ban_chat_member(message.chat.id, t.id); await message.bot.unban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Kicked {t.mention_html()}")

@router.message(Command("dban"))
@_guard
@_need_reply
async def cmd_dban(message: Message):
    t = message.reply_to_message.from_user
    try: await message.reply_to_message.delete()
    except Exception: pass
    try: await message.bot.ban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Deleted + banned.")

@router.message(Command("mute"))
@_guard
@_need_reply
async def cmd_mute(message: Message, command: CommandObject):
    t = message.reply_to_message.from_user
    args = (command.args or "").split(); dur = parse_duration(args[0]) if args else 86400
    if not dur: dur = 86400
    until = datetime.utcnow() + timedelta(seconds=dur)
    try: await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_muted(), until_date=until)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Muted for {dur}s")

@router.message(Command("unmute"))
@_guard
@_need_reply
async def cmd_unmute(message: Message):
    t = message.reply_to_message.from_user
    try: await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_full())
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Unmuted {t.mention_html()}")

@router.message(Command("warn"))
@_guard
@_need_reply
async def cmd_warn(message: Message, command: CommandObject):
    t = message.reply_to_message.from_user; r = command.args
    async with SessionLocal() as s:
        s.add(Warning(group_chat_id=message.chat.id, user_id=t.id, reason=r)); await s.flush()
        cnt = len((await s.execute(select(Warning).where(Warning.group_chat_id == message.chat.id, Warning.user_id == t.id))).scalars().all())
        grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        limit = grp.warn_limit if grp else 3; action = grp.warn_action if grp else "kick"
        await s.commit()
    await message.answer(f"{ce('star')} Warning {cnt}/{limit} for {t.mention_html()}")
    if cnt >= limit:
        try:
            if action == "ban": await message.bot.ban_chat_member(message.chat.id, t.id)
            elif action == "kick":
                await message.bot.ban_chat_member(message.chat.id, t.id); await message.bot.unban_chat_member(message.chat.id, t.id)
            elif action == "mute": await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_muted())
            await message.answer(f"{ce('crown')} Auto-{action} executed.")
        except Exception as e: await message.answer(f"Auto-action failed: {e}")

@router.message(Command("warnings"))
async def cmd_warnings(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    t = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    async with SessionLocal() as s:
        rows = (await s.execute(select(Warning).where(Warning.group_chat_id == message.chat.id, Warning.user_id == t.id))).scalars().all()
    if not rows: return await message.reply(f"{ce('check')} No warnings.")
    text = f"{ce('star')} <b>Warnings for {t.mention_html()}</b>\n\n"
    for i, w in enumerate(rows, 1): text += f"{i}. {w.reason or '—'}\n"
    await message.reply(text)

@router.message(Command("resetwarns"))
@_guard
@_need_reply
async def cmd_resetwarns(message: Message):
    t = message.reply_to_message.from_user
    async with SessionLocal() as s:
        await s.execute(delete(Warning).where(Warning.group_chat_id == message.chat.id, Warning.user_id == t.id)); await s.commit()
    await message.answer(f"{ce('check')} Warnings reset.")

@router.message(Command("warnlimit"))
@_guard
async def cmd_warnlimit(message: Message, command: CommandObject):
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /warnlimit <n> [kick|ban|mute]")
    limit = int(args[0]); action = args[1] if len(args) > 1 else "kick"
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        if not grp:
            grp = Group(chat_id=message.chat.id, title=message.chat.title); s.add(grp)
        grp.warn_limit = limit; grp.warn_action = action; await s.commit()
    await message.answer(f"{ce('check')} Limit {limit}, action {action}.")

@router.message(Command("pin"))
@_guard
@_need_reply
async def cmd_pin(message: Message):
    try: await message.bot.pin_chat_message(message.chat.id, message.reply_to_message.message_id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Pinned.")

@router.message(Command("unpin"))
@_guard
@_need_reply
async def cmd_unpin(message: Message):
    try: await message.bot.unpin_chat_message(message.chat.id, message.reply_to_message.message_id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Unpinned.")

@router.message(Command("del"))
@_guard
@_need_reply
async def cmd_del(message: Message):
    try:
        await message.reply_to_message.delete(); await message.delete()
    except Exception as e: await message.answer(f"Fail: {e}")

# ─── Welcome/Leave commands (owner) ────────────────────────────────────────
@router.message(Command("setwelcome"))
async def cmd_setwelcome(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    # Simplify — use /admin web page to edit welcome
    return await message.answer(
        f"{ce('star')} <b>Welcome edit:</b> use the web admin panel\n"
        f"<code>/admin?key=YOUR_KEY</code>"
    )

@router.message(Command("setleave"))
async def cmd_setleave(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /setleave <chat_id>")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == int(args[0])))).scalar_one_or_none()
        if grp:
            grp.leave_text = command.args[len(args[0]):].strip()[:1000] or None
            await s.commit()
    await message.answer(f"{ce('check')} Leave updated.")

@router.message(Command("leave"))
async def cmd_leave(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        tpl = (grp.leave_text if grp else None) or DEFAULT_LEAVE
    await message.answer("Preview:\n\n" + render_template(tpl, member=message.from_user))

@router.message(Command("resetwelcome", "resetleave"))
async def cmd_reset_text(message: Message):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp:
            grp.welcome_text = None; grp.leave_text = None; await s.commit()
    await message.answer(f"{ce('check')} Reset.")

@router.message(Command("welcomeon", "welcomeoff", "leaveon", "leaveoff"))
async def cmd_toggle(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    cmd = message.text.split()[0].lstrip("/").lower()
    field = "welcome" if "welcome" in cmd else "leave"
    on = cmd.endswith("on")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp:
            setattr(grp, f"{field}_on", on); await s.commit()
    await message.answer(f"{ce('check')} {field.title()} {'enabled' if on else 'disabled'}.")

# ─── /myref ────────────────────────────────────────────────────────────────
@router.message(Command("myref"))
async def my_ref_list(message: Message):
    if message.chat.type != "private":
        return await message.answer(f"{ce('star')} Use /myref in PM.")
    me = await message.bot.get_me()
    async with SessionLocal() as s:
        giveaways = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                      .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
        if not giveaways: return await message.answer(f"{ce('star')} No active giveaways.")
        text = f"{ce('star')} <b>Your Referral Links</b>\n\n"
        for g in giveaways:
            refs = (await s.execute(select(func.count(Referral.id)).where(
                Referral.giveaway_id == g.id, Referral.referrer_id == message.from_user.id))).scalar() or 0
            link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
            text += (f"{ce('crown')} <b>#{g.id} {html.escape(g.title or '')}</b>\n"
                     f"  {ce('sparkle')} {refs}/{g.required_referrals}\n  <code>{link}</code>\n\n")
        await message.answer(text)

# ─── Participate callback ──────────────────────────────────────────────────
@router.callback_query(F.data.startswith("gw_enter_"))
async def gw_enter(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    uid = cb.from_user.id
    me = await cb.bot.get_me()
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active: return await cb.answer("Giveaway ended.", show_alert=True)
        existing = (await s.execute(select(Participant).where(
            Participant.giveaway_id == gw_id, Participant.user_id == uid))).scalar_one_or_none()
        if existing: return await cb.answer("✅ Already entered!", show_alert=True)

        # Force-join check
        fj = (await s.execute(select(GroupForceJoin).where(
            GroupForceJoin.group_chat_id == gw.group_chat_id))).scalars().all()
        missing = []
        for r in fj:
            is_member, checked_ok = await user_in_channel(cb.bot, r.channel_chat_id, uid)
            if checked_ok and not is_member: missing.append(r)
        if missing:
            join_btns = []
            for r in missing:
                if r.channel_username:
                    join_btns.append([InlineKeyboardButton(
                        text=f"📢 Join {r.channel_username}",
                        url=f"https://t.me/{r.channel_username.lstrip('@')}")])
            await cb.answer("❌ Join required channels first!", show_alert=True)
            try:
                await cb.bot.send_message(uid,
                    f"{ce('check')} <b>Join these channels first</b>\n\n{ce('star')} Then tap Participate again.",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=join_btns) if join_btns else None)
            except Exception: pass
            return

        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == uid))).scalar() or 0
        if refs < gw.required_referrals:
            await cb.answer(f"❌ Incomplete referrals!\nStart @{me.username} in PM", show_alert=True)
            try:
                await cb.bot.send_message(uid,
                    f"{ce('star_eyes')} <b>Referrals incomplete!</b>\n\n"
                    f"{ce('sparkle')} Need: <b>{gw.required_referrals}</b>\n"
                    f"{ce('check2')} Have: <b>{refs}</b>\n\n"
                    f"{ce('heart')} Open <b>@{me.username}</b> in PM and use /myref or /setcard!")
            except Exception: pass
            return
        s.add(Participant(giveaway_id=gw_id, user_id=uid, referral_count=refs))
        await s.commit()
    await cb.answer("🎉 You're in! Good luck!", show_alert=True)

# ─── Message counter (MUST be last) ────────────────────────────────────────
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def count_message(message: Message):
    if message.text and message.text.startswith("/"): return
    if message.from_user and message.from_user.is_bot: return
    if not message.from_user: return
    async with SessionLocal() as s:
        counter = (await s.execute(select(MessageCount).where(
            MessageCount.group_chat_id == message.chat.id,
            MessageCount.user_id == message.from_user.id,
        ))).scalar_one_or_none()
        if counter: counter.count += 1
        else:
            s.add(MessageCount(group_chat_id=message.chat.id,
                               user_id=message.from_user.id, count=1))
        await s.commit()

# ═════════════════════════════════════════════════════════════════════════
# WEB APP
# ═════════════════════════════════════════════════════════════════════════
web = FastAPI(title="Premium Bot")

def _esc(x): return html.escape(str(x or ""))
def _fmt(d): return d.strftime("%b %d, %Y") if d else "—"

@web.get("/", response_class=HTMLResponse)
async def home():
    try: template = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    except Exception as e: return HTMLResponse(f"<h1>Template missing</h1><p>{e}</p>")
    async with SessionLocal() as s:
        total_users = (await s.execute(select(func.count(User.id)))).scalar() or 0
        total_groups = (await s.execute(select(func.count(Group.id)))).scalar() or 0
        total_parts = (await s.execute(select(func.count(Participant.id)))).scalar() or 0
        active_gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                     .order_by(Giveaway.id.desc()).limit(20))).scalars().all()
        winners_raw = (await s.execute(select(Winner).order_by(Winner.id.desc()).limit(20))).scalars().all()
        users = (await s.execute(select(User).order_by(User.created_at.desc()).limit(200))).scalars().all()
        groups = (await s.execute(select(Group).order_by(Group.created_at.desc()).limit(50))).scalars().all()
        ref_counts = dict((await s.execute(select(Referral.referrer_id, func.count(Referral.id))
                                           .group_by(Referral.referrer_id))).all())
        part_counts = dict((await s.execute(select(Participant.user_id, func.count(Participant.id))
                                            .group_by(Participant.user_id))).all())
        msg_counts = dict((await s.execute(select(MessageCount.user_id, func.sum(MessageCount.count))
                                           .group_by(MessageCount.user_id))).all())

    if active_gw:
        gw_html = '<div class="grid">'
        for g in active_gw:
            gw_html += (f'<div class="card"><div class="tag">#{g.id}</div>'
                        f'<h3>{_esc(g.title)}</h3>'
                        f'<div class="prize">💰 {_esc(g.prize or "?")}</div>'
                        f'<div class="meta">👑 Host: {_esc(g.host_username or "—")}</div>'
                        f'<div class="meta">🔗 <b>{g.required_referrals}</b> referrals</div>'
                        f'<div class="meta">📅 {_fmt(g.created_at)}</div></div>')
        gw_html += '</div>'
    else: gw_html = '<div class="empty">No active giveaways.</div>'

    if users:
        uhtml = '<table><thead><tr><th>Name</th><th>Username</th><th>Referrals</th><th>Messages</th><th>Level</th></tr></thead><tbody>'
        for u in users:
            name = _esc(u.first_name or "—"); uname = f"@{_esc(u.username)}" if u.username else "—"
            msgs = msg_counts.get(u.telegram_id, 0) or 0
            lvl = get_level_info(msgs)
            uhtml += (f'<tr><td><b>{name}</b></td><td class="uname">{uname}</td>'
                      f'<td><span class="badge">{ref_counts.get(u.telegram_id, 0)}</span></td>'
                      f'<td><span class="badge">{msgs}</span></td>'
                      f'<td><span class="badge">LVL {lvl["number"]} {lvl["name"]}</span></td></tr>')
        uhtml += '</tbody></table>'
    else: uhtml = '<div class="empty">No members yet.</div>'

    if groups:
        ghtml = '<table><thead><tr><th>Group</th><th>Welcome</th><th>Leave</th><th>Since</th></tr></thead><tbody>'
        for g in groups:
            ghtml += (f'<tr><td><b>{_esc(g.title or "Unknown")}</b></td>'
                      f'<td>{"✅" if g.welcome_on else "❌"}</td>'
                      f'<td>{"✅" if g.leave_on else "❌"}</td>'
                      f'<td class="muted">{_fmt(g.created_at)}</td></tr>')
        ghtml += '</tbody></table>'
    else: ghtml = '<div class="empty">No groups yet.</div>'

    page = (template.replace("__TOTAL_USERS__", str(total_users))
            .replace("__TOTAL_GROUPS__", str(total_groups))
            .replace("__ACTIVE_GIVEAWAYS__", str(len(active_gw)))
            .replace("__TOTAL_PARTICIPANTS__", str(total_parts))
            .replace("__GIVEAWAYS_HTML__", gw_html)
            .replace("__USERS_HTML__", uhtml)
            .replace("__GROUPS_HTML__", ghtml))
    return HTMLResponse(page)

@web.get("/admin", response_class=HTMLResponse)
async def admin_page(key: str = "", saved: str = ""):
    if key != ADMIN_KEY:
        return HTMLResponse("""<html><head><title>Admin</title><style>
        body{background:#050d09;color:#fff;font-family:sans-serif;padding:40px;max-width:600px;margin:0 auto;}
        input{padding:12px;font-size:16px;background:#0f1f18;border:1px solid #1a3327;color:#fff;border-radius:8px;width:100%;box-sizing:border-box;}
        button{padding:12px 24px;background:#10b981;color:#04110b;border:0;border-radius:8px;font-weight:700;cursor:pointer;font-size:16px;margin-top:12px;}
        h1{color:#10b981;} form{display:flex;flex-direction:column;gap:12px;}
        </style></head><body><h1>🔒 Admin</h1>
        <form method="get" action="/admin"><input name="key" placeholder="Admin key" required/>
        <button type="submit">Enter</button></form></body></html>""")

    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        bots = (await s.execute(select(BotConfig).order_by(BotConfig.id.desc()))).scalars().all()
    welcome_val = (grp.welcome_text if grp else None) or DEFAULT_WELCOME
    welcome_btn_val = (grp.welcome_button_text if grp else None) or DEFAULT_WELCOME_BTN
    bots_html = "".join(
        f'<li><b>@{_esc(b.bot_username or "?")}</b> — {"🟢 ACTIVE" if b.is_active else "⚪ inactive"}</li>'
        for b in bots) or "<li>No custom bots — using env BOT_TOKEN</li>"
    saved_msg = ""
    if saved == "1": saved_msg = '<div style="background:#10b981;color:#04110b;padding:12px;border-radius:8px;margin-bottom:20px;">✅ Saved!</div>'
    elif saved == "bot": saved_msg = '<div style="background:#10b981;color:#04110b;padding:12px;border-radius:8px;margin-bottom:20px;">✅ Bot added! Restart service.</div>'

    return HTMLResponse(f"""<html><head><title>Admin</title><style>
    body{{background:#050d09;color:#fff;font-family:sans-serif;padding:24px;max-width:900px;margin:0 auto;}}
    input,textarea{{padding:12px;font-size:14px;background:#0f1f18;border:1px solid #1a3327;color:#fff;border-radius:8px;width:100%;box-sizing:border-box;font-family:monospace;}}
    textarea{{min-height:180px;resize:vertical;}}
    button{{padding:12px 24px;background:#10b981;color:#04110b;border:0;border-radius:8px;font-weight:700;cursor:pointer;font-size:16px;margin-top:12px;}}
    h1,h2{{color:#10b981;}} .section{{background:#0f1f18;border:1px solid #1a3327;border-radius:12px;padding:24px;margin-bottom:24px;}}
    label{{display:block;color:#e5c158;font-weight:600;margin:16px 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:1px;}}
    .hint{{color:#94a3b8;font-size:13px;margin:4px 0 8px;}} code{{background:#0a1a13;padding:2px 6px;border-radius:4px;color:#10b981;}}
    </style></head><body><h1>⚙️ Admin Panel</h1>{saved_msg}
    <div class="section"><h2>🎉 Welcome Message</h2>
    <form method="post" action="/admin/save"><input type="hidden" name="key" value="{key}"/>
    <label>Welcome Text (HTML)</label><textarea name="welcome_text">{_esc(welcome_val)}</textarea>
    <label>Welcome Button Text</label><input name="welcome_button_text" value="{_esc(welcome_btn_val)}"/>
    <button type="submit">💾 Save</button></form></div>
    <div class="section"><h2>🤖 Bots</h2><ul>{bots_html}</ul>
    <form method="post" action="/admin/bot"><input type="hidden" name="key" value="{key}"/>
    <label>Bot Token</label><input name="token" placeholder="123456:ABC..." required/>
    <label>Bot Name</label><input name="name" placeholder="My Bot"/>
    <button type="submit">➕ Add Bot</button></form></div>
    <p style="text-align:center;margin-top:40px;"><a href="/" style="color:#10b981;">← Back</a></p>
    </body></html>""")

@web.post("/admin/save")
async def admin_save(key: str = Form(...), welcome_text: str = Form(""), welcome_button_text: str = Form("")):
    if key != ADMIN_KEY: return RedirectResponse("/admin", status_code=302)
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp:
            grp.welcome_text = welcome_text.strip() or None
            grp.welcome_button_text = welcome_button_text.strip() or None
            await s.commit()
    return RedirectResponse(f"/admin?key={key}&saved=1", status_code=302)

@web.post("/admin/bot")
async def admin_bot(key: str = Form(...), token: str = Form(...), name: str = Form("")):
    if key != ADMIN_KEY: return RedirectResponse("/admin", status_code=302)
    token = token.strip()
    try:
        import aiohttp
        async with aiohttp.ClientSession() as sess:
            async with sess.get(f"https://api.telegram.org/bot{token}/getMe",
                                timeout=aiohttp.ClientTimeout(total=10)) as r:
                data = await r.json()
                if not data.get("ok"): return RedirectResponse(f"/admin?key={key}&error=invalid", status_code=302)
                info = data["result"]
    except Exception: return RedirectResponse(f"/admin?key={key}&error=verify", status_code=302)
    async with SessionLocal() as s:
        await s.execute(sql_text("UPDATE bot_configs SET is_active = 0"))
        s.add(BotConfig(bot_token=token, bot_username=info.get("username"),
                       bot_name=name.strip() or info.get("first_name", ""), is_active=True))
        await s.commit()
    return RedirectResponse(f"/admin?key={key}&saved=bot", status_code=302)

@web.get("/api/stats")
async def api_stats():
    async with SessionLocal() as s:
        return {
            "users": (await s.execute(select(func.count(User.id)))).scalar() or 0,
            "groups": (await s.execute(select(func.count(Group.id)))).scalar() or 0,
            "giveaways": (await s.execute(select(func.count(Giveaway.id)).where(Giveaway.is_active == True))).scalar() or 0,
            "participants": (await s.execute(select(func.count(Participant.id)))).scalar() or 0,
        }

@web.get("/health")
async def health(): return {"status": "ok"}

# ═════════════════════════════════════════════════════════════════════════
async def main():
    print("═" * 60, flush=True)
    print("🚀 Starting Premium Bot", flush=True)
    print(f"   PORT: {WEB_PORT} · OWNER: {OWNER_ID}", flush=True)

    config = uvicorn.Config(web, host="0.0.0.0", port=WEB_PORT, log_level="info",
                            access_log=False, loop="asyncio")
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve(), name="uvicorn")
    for _ in range(100):
        await asyncio.sleep(0.1)
        if getattr(server, "started", False):
            print(f"✅ Web on 0.0.0.0:{WEB_PORT}", flush=True); break

    try:
        await init_db()
        print("✅ DB ready", flush=True)
    except Exception as e:
        print(f"❌ DB fail: {e}", flush=True); server_task.cancel(); raise SystemExit(1)

    bot_token = await get_active_bot_token()
    if not bot_token:
        print("❌ No BOT_TOKEN", flush=True); server_task.cancel(); raise SystemExit(1)

    bot = Bot(token=bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        me = await bot.get_me()
        print(f"✅ Bot: @{me.username}", flush=True)
    except Exception as e:
        print(f"❌ Bot invalid: {e}", flush=True); server_task.cancel(); raise SystemExit(1)

    dp = Dispatcher(); dp.include_router(router)
    print("🔄 Polling...", flush=True)
    try:
        await dp.start_polling(bot)
    finally:
        print("🛑 Shutdown", flush=True); server_task.cancel()
        try: await server_task
        except Exception: pass

if __name__ == "__main__":
    asyncio.run(main())
