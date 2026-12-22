"""
MandiP2P Premium Bot v6
=======================
- Auto-mute on join until both channels joined
- Welcome with 2 join buttons (MandiP2P + Private) + Verify
- Link/forward auto-delete + Escrow reply
- /dltm — toggle warn-3x-then-permamute mode
- /sndm — send message as bot (preserves premium emoji)
- Black bg + white glow GIVEAWAY banner with @MandiP2P
- Website live dashboard (auto-refresh 5s)
"""
import asyncio, html, io, math, os, random, re
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

import uvicorn
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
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

# ═══════════════════════════════════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════════════════════════════════
BOT_TOKEN_ENV = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "9281506951"))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
WEB_PORT = int(os.getenv("PORT") or os.getenv("WEB_PORT") or "8000")
ADMIN_KEY = os.getenv("ADMIN_KEY", "owner123")
TEMPLATES = Path(__file__).parent / "templates"

BOT_DISPLAY_NAME = "MandiP2P"
MAIN_GROUP_ID = -1005984154190  # main group where auto-mute applies

# Force-join: user must be in BOTH to chat/participate
FORCE_JOIN_CHANNELS = [
    {"chat_id": "@MandiP2P", "invite": "https://t.me/MandiP2P", "name": "MandiP2P"},
    {"chat_id": -5214885973, "invite": "https://t.me/+sxreBVvIsmI2YWNh", "name": "Private"},
]

ESCROW_REPLY = (
    "🚨 <b>Escrow Soon Available!</b>\n"
    "💼 Contact admin @irelatable for safe deal.\n"
    "⚠️ Don't deal without escrow!"
)

LINK_PATTERN = re.compile(r'(https?://\S+|t\.me/\S+|telegram\.me/\S+|www\.\S+)', re.IGNORECASE)

# ═══════════════════════════════════════════════════════════════════════
# CUSTOM EMOJIS (SAME — 52 total)
# ═══════════════════════════════════════════════════════════════════════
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

# ═══════════════════════════════════════════════════════════════════════
# LEVELS + TIER STYLES (SAME)
# ═══════════════════════════════════════════════════════════════════════
LEVELS = [(0,"NOVICE"),(100,"ACTIVE"),(500,"PRO"),(1000,"ELITE"),
          (2500,"LEGEND"),(5000,"MYTHIC"),(10000,"IMMORTAL")]

def get_level_info(msg_count):
    cur_idx = 0
    for i, (threshold, name) in enumerate(LEVELS):
        if msg_count >= threshold: cur_idx = i
        else: break
    next_thresh = LEVELS[cur_idx + 1][0] if cur_idx + 1 < len(LEVELS) else None
    if next_thresh:
        span = next_thresh - LEVELS[cur_idx][0]
        progress = min(1.0, max(0.0, (msg_count - LEVELS[cur_idx][0]) / span)) if span > 0 else 1.0
        progress_text = f"{msg_count} / {next_thresh}"
    else:
        progress = 1.0; progress_text = f"{msg_count} · MAX"
    return {"number": cur_idx + 1, "name": LEVELS[cur_idx][1],
            "progress_ratio": progress, "progress_text": progress_text,
            "next_threshold": next_thresh}

TIER_STYLES = {
    "member": {"accent":(180,128,255),"accent_strong":(139,61,255),
               "bg_top":(11,9,18),"bg_bot":(7,7,9),"border":(180,128,255),
               "chip_text":"TIER 1","role_label":"★ MEMBER","role_name":"MEMBER"},
    "admin": {"accent":(184,220,255),"accent_strong":(139,61,255),
              "bg_top":(14,11,26),"bg_bot":(7,7,10),"border":(184,220,255),
              "chip_text":"TIER 2","role_label":"🛡 ADMIN","role_name":"ADMIN"},
    "owner": {"accent":(243,227,184),"accent_strong":(216,180,90),
              "bg_top":(19,11,32),"bg_bot":(7,6,10),"border":(243,227,184),
              "chip_text":"MAX","role_label":"👑 OWNER","role_name":"OWNER"},
}

# ═══════════════════════════════════════════════════════════════════════
# MODELS
# ═══════════════════════════════════════════════════════════════════════
class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    telegram_id = Column(BigInteger, unique=True, index=True, nullable=False)
    username = Column(String(64)); first_name = Column(String(128))
    created_at = Column(DateTime, default=datetime.utcnow)

class Group(Base):
    __tablename__ = "groups"
    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, unique=True, index=True, nullable=False)
    title = Column(String(256))
    welcome_on = Column(Boolean, default=True); leave_on = Column(Boolean, default=True)
    welcome_text = Column(Text); leave_text = Column(Text)
    welcome_button_text = Column(String(128)); welcome_button_url = Column(String(512))
    warn_limit = Column(Integer, default=3); warn_action = Column(String(32), default="kick")
    # NEW columns
    link_purge_mode = Column(Boolean, default=False)  # /dltm toggle
    auto_mute_on_join = Column(Boolean, default=True)  # mute new joins
    created_at = Column(DateTime, default=datetime.utcnow)

class Settings(Base):
    __tablename__ = "settings"
    key = Column(String(64), primary_key=True); value = Column(Text)

class BotConfig(Base):
    __tablename__ = "bot_configs"
    id = Column(Integer, primary_key=True)
    bot_token = Column(String(128), unique=True, nullable=False)
    bot_username = Column(String(64)); bot_name = Column(String(128))
    is_active = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class UserCard(Base):
    __tablename__ = "user_cards"
    id = Column(Integer, primary_key=True)
    telegram_id = Column(BigInteger, unique=True, index=True, nullable=False)
    bio = Column(Text); r_status = Column(String(128))
    ac_status = Column(String(16), default="ONLINE")
    avatar_url = Column(String(512)); avatar_file_id = Column(String(256))
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class MessageCount(Base):
    __tablename__ = "message_counts"
    __table_args__ = (UniqueConstraint("group_chat_id","user_id",name="uq_mc"),)
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True); user_id = Column(BigInteger, index=True)
    count = Column(Integer, default=0)

class Giveaway(Base):
    __tablename__ = "giveaways"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    title = Column(String(256)); description = Column(Text)
    prize = Column(Text); host_username = Column(String(128))
    rules = Column(Text)
    required_referrals = Column(Integer, default=3)
    duration_hours = Column(Integer, default=None)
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
    referrer_id = Column(BigInteger, index=True); referred_id = Column(BigInteger, index=True)
    verified = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Winner(Base):
    __tablename__ = "winners"
    id = Column(Integer, primary_key=True)
    giveaway_id = Column(Integer, ForeignKey("giveaways.id"), index=True)
    user_id = Column(BigInteger); is_random = Column(Boolean, default=True)
    selected_at = Column(DateTime, default=datetime.utcnow)

class Warning(Base):
    __tablename__ = "warnings"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True); user_id = Column(BigInteger, index=True)
    reason = Column(Text); created_at = Column(DateTime, default=datetime.utcnow)

class ModLog(Base):
    __tablename__ = "mod_logs"
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    admin_id = Column(BigInteger); target_id = Column(BigInteger)
    action = Column(String(64)); reason = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

# NEW tables
class PendingVerification(Base):
    __tablename__ = "pending_verifications"
    __table_args__ = (UniqueConstraint("group_chat_id","user_id",name="uq_pv"),)
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class LinkWarn(Base):
    __tablename__ = "link_warns"
    __table_args__ = (UniqueConstraint("group_chat_id","user_id",name="uq_lw"),)
    id = Column(Integer, primary_key=True)
    group_chat_id = Column(BigInteger, index=True)
    user_id = Column(BigInteger, index=True)
    count = Column(Integer, default=0)
    permanently_muted = Column(Boolean, default=False)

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
            "ALTER TABLE giveaways ADD COLUMN duration_hours INTEGER",
            "ALTER TABLE groups ADD COLUMN welcome_button_text VARCHAR(128)",
            "ALTER TABLE groups ADD COLUMN welcome_button_url VARCHAR(512)",
            "ALTER TABLE groups ADD COLUMN link_purge_mode BOOLEAN DEFAULT 0",
            "ALTER TABLE groups ADD COLUMN auto_mute_on_join BOOLEAN DEFAULT 1",
        ):
            try: await conn.execute(sql_text(ddl))
            except Exception: pass

# ═══════════════════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════════════════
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
    """Returns (is_member, checked_ok). If bot can't check, returns (True, False) = lenient."""
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return (m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR), True)
    except Exception:
        return (True, False)

async def check_force_join(bot, user_id):
    """Check all FORCE_JOIN_CHANNELS. Returns (all_joined, missing_channels_list)."""
    missing = []
    for ch in FORCE_JOIN_CHANNELS:
        joined, checked = await user_in_channel(bot, ch["chat_id"], user_id)
        if checked and not joined:
            missing.append(ch)
    return (len(missing) == 0, missing)

async def unmute_user(bot, chat_id, user_id):
    """Full permissions restore."""
    try:
        await bot.restrict_chat_member(chat_id, user_id, permissions=ChatPermissions(
            can_send_messages=True, can_send_audios=True, can_send_documents=True,
            can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
            can_send_voice_notes=True, can_send_polls=True,
            can_send_other_messages=True, can_add_web_page_previews=True,
        ))
        return True
    except Exception as e:
        print(f"Unmute failed: {e}", flush=True)
        return False

async def mute_user(bot, chat_id, user_id):
    try:
        await bot.restrict_chat_member(chat_id, user_id, permissions=ChatPermissions(can_send_messages=False))
        return True
    except Exception as e:
        print(f"Mute failed: {e}", flush=True)
        return False

async def get_user_role(bot, user_id, chat_id=None):
    if user_id == OWNER_ID: return "owner"
    if chat_id:
        try:
            m = await bot.get_chat_member(chat_id, user_id)
            if m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR): return "admin"
        except Exception: pass
    return "member"

async def get_user_messages(user_id, chat_id=None):
    async with SessionLocal() as s:
        if chat_id:
            row = (await s.execute(select(MessageCount.count).where(
                MessageCount.user_id == user_id, MessageCount.group_chat_id == chat_id))).scalar_one_or_none()
            return row or 0
        return (await s.execute(select(func.coalesce(func.sum(MessageCount.count), 0))
                                .where(MessageCount.user_id == user_id))).scalar() or 0

async def is_giveaway_expired(gw):
    if not gw.duration_hours: return False
    return datetime.utcnow() > (gw.created_at + timedelta(hours=gw.duration_hours))

async def mark_expired_if_needed(gw):
    if await is_giveaway_expired(gw) and gw.is_active:
        async with SessionLocal() as s:
            g = (await s.execute(select(Giveaway).where(Giveaway.id == gw.id))).scalar_one_or_none()
            if g and g.is_active:
                g.is_active = False; g.ended_at = datetime.utcnow()
                await s.commit()
                return True
    return False

# ═══════════════════════════════════════════════════════════════════════
# DEFAULT TEMPLATES
# ═══════════════════════════════════════════════════════════════════════
DEFAULT_WELCOME = (
    f"{ce('crown')} <b>Welcome to {{chat_name}}</b> {ce('crown')}\n\n"
    f"{ce('star_eyes')} {{mention}} just joined! {ce('star_eyes')}\n\n"
    f"{ce('ring')} <b>Name:</b> {{first_name}}\n"
    f"{ce('heart')} <b>Username:</b> {{username}}\n"
    f"{ce('sparkle')} <b>Member #</b>{{member_count}}"
)
DEFAULT_LEAVE = (
    f"{ce('white_heart')} <b>{{first_name}}</b> left the group.\n"
    f"{ce('rose')} We'll miss you — members: {{member_count}}"
)
DEFAULT_WELCOME_BTN = "Check Active Giveaway"

# ═══════════════════════════════════════════════════════════════════════
# FONTS
# ═══════════════════════════════════════════════════════════════════════
def get_font(size, bold=False, italic=False):
    from PIL import ImageFont
    if bold and italic:
        paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf"]
    elif bold:
        paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
    elif italic:
        paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf"]
    else:
        paths = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
    for p in paths:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except Exception: continue
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, size)
            except Exception: continue
    try: return ImageFont.load_default(size=size)
    except Exception: return ImageFont.load_default()

# ═══════════════════════════════════════════════════════════════════════
# NEW GIVEAWAY BANNER — Black bg + White glow + GIVEAWAY + @MandiP2P
# ═══════════════════════════════════════════════════════════════════════
def generate_giveaway_image(title, prize, host_username="@MandiP2P", owner_username="@irelatable"):
    from PIL import Image, ImageDraw
    W, H = 800, 500
    img = Image.new("RGB", (W, H), (0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Border (subtle white)
    draw.rectangle((10, 10, W-10, H-10), outline=(60, 60, 60), width=2)

    # "GIVEAWAY" — big bold italic with white glow
    f_big = get_font(130, bold=True, italic=True)
    text = "GIVEAWAY"
    bbox = draw.textbbox((0, 0), text, font=f_big)
    tw = bbox[2] - bbox[0]
    tx = (W - tw) // 2
    ty = 55
    # Layered glow (dark → light → white)
    for w, c in [(20, (25, 25, 25)), (16, (45, 45, 45)), (12, (75, 75, 75)),
                 (8, (120, 120, 120)), (4, (180, 180, 180))]:
        draw.text((tx, ty), text, font=f_big, fill=(255, 255, 255),
                  stroke_width=w, stroke_fill=c)
    draw.text((tx, ty), text, font=f_big, fill=(255, 255, 255))

    # "@MandiP2P" — below, smaller with glow
    f_name = get_font(56, bold=True)
    nt = "@MandiP2P"
    bbox2 = draw.textbbox((0, 0), nt, font=f_name)
    nw = bbox2[2] - bbox2[0]
    nx = (W - nw) // 2
    ny = 230
    for w, c in [(12, (40, 40, 40)), (8, (80, 80, 80)), (4, (140, 140, 140))]:
        draw.text((nx, ny), nt, font=f_name, fill=(255, 255, 255),
                  stroke_width=w, stroke_fill=c)
    draw.text((nx, ny), nt, font=f_name, fill=(255, 255, 255))

    # Divider line
    draw.line((W//2 - 150, 320, W//2 + 150, 320), fill=(120, 120, 120), width=2)

    # Hosted by / Owner
    f_small = get_font(28, bold=True, italic=True)
    l1 = f"Hosted by {host_username}"
    b1 = draw.textbbox((0, 0), l1, font=f_small)
    draw.text(((W - (b1[2]-b1[0])) // 2, 345), l1, font=f_small, fill=(255, 255, 255))

    l2 = f"Owner {owner_username}"
    b2 = draw.textbbox((0, 0), l2, font=f_small)
    draw.text(((W - (b2[2]-b2[0])) // 2, 400), l2, font=f_small, fill=(230, 230, 230))

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90)
    return out.getvalue()

# ═══════════════════════════════════════════════════════════════════════
# CUTE CAT + CARD (SAME — unchanged)
# ═══════════════════════════════════════════════════════════════════════
def draw_cute_cat(draw, x, y, size):
    draw.ellipse((x, y, x+size, y+size), fill=(255, 230, 200), outline=(180, 128, 255), width=3)
    draw.polygon([(x+size*0.13, y+size*0.28), (x+size*0.30, y-size*0.15), (x+size*0.45, y+size*0.25)],
                 fill=(255, 230, 200), outline=(180, 128, 255))
    draw.polygon([(x+size*0.55, y+size*0.25), (x+size*0.70, y-size*0.15), (x+size*0.87, y+size*0.28)],
                 fill=(255, 230, 200), outline=(180, 128, 255))
    draw.polygon([(x+size*0.25, y+size*0.16), (x+size*0.30, y-size*0.02), (x+size*0.40, y+size*0.13)],
                 fill=(255, 190, 210))
    draw.polygon([(x+size*0.60, y+size*0.13), (x+size*0.70, y-size*0.02), (x+size*0.75, y+size*0.16)],
                 fill=(255, 190, 210))
    draw.ellipse((x+size*0.30, y+size*0.44, x+size*0.42, y+size*0.58), fill=(40, 30, 60))
    draw.ellipse((x+size*0.58, y+size*0.44, x+size*0.70, y+size*0.58), fill=(40, 30, 60))
    draw.ellipse((x+size*0.33, y+size*0.47, x+size*0.37, y+size*0.51), fill=(255, 255, 255))
    draw.ellipse((x+size*0.61, y+size*0.47, x+size*0.65, y+size*0.51), fill=(255, 255, 255))
    draw.polygon([(x+size*0.47, y+size*0.64), (x+size*0.53, y+size*0.64), (x+size*0.50, y+size*0.69)],
                 fill=(255, 140, 170))
    try:
        draw.arc((x+size*0.35, y+size*0.68, x+size*0.5, y+size*0.82), start=340, end=20,
                 fill=(40, 30, 60), width=3)
        draw.arc((x+size*0.5, y+size*0.68, x+size*0.65, y+size*0.82), start=160, end=200,
                 fill=(40, 30, 60), width=3)
    except Exception: pass
    draw.ellipse((x+size*0.16, y+size*0.64, x+size*0.30, y+size*0.76), fill=(255, 180, 200, 180))
    draw.ellipse((x+size*0.70, y+size*0.64, x+size*0.84, y+size*0.76), fill=(255, 180, 200, 180))
    for wy in [0.6, 0.68]:
        draw.line((x+size*0.05, y+size*wy, x+size*0.18, y+size*(wy+0.02)), fill=(120, 100, 150), width=2)
        draw.line((x+size*0.82, y+size*wy, x+size*0.95, y+size*(wy+0.02)), fill=(120, 100, 150), width=2)

def generate_card_png(username, bio, avatar_bytes, ac_status, r_status, level_info, msg_count, tier="member"):
    from PIL import Image, ImageDraw, ImageFilter
    W, H = 1200, 340
    style = TIER_STYLES[tier]
    accent, accent_strong, border_col = style["accent"], style["accent_strong"], style["border"]
    img = Image.new("RGBA", (W, H), (7, 7, 9, 255))
    draw = ImageDraw.Draw(img)
    bg_top, bg_bot = style["bg_top"], style["bg_bot"]
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(bg_top[0]+(bg_bot[0]-bg_top[0])*t),
                                          int(bg_top[1]+(bg_bot[1]-bg_top[1])*t),
                                          int(bg_top[2]+(bg_bot[2]-bg_top[2])*t), 255))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-80, 60, 280, 420), fill=(*accent_strong, 160))
    gd.ellipse((W-260, -80, W, 220), fill=(*accent_strong, 110))
    gd.ellipse((W-500, H-150, W-100, H+150), fill=(*accent, 70))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=90))
    img = Image.alpha_composite(img, glow)
    draw = ImageDraw.Draw(img)
    for x in range(0, W, 26):
        for y in range(0, H, 26):
            draw.point((x, y), fill=(*accent, 28))
    draw.rounded_rectangle((2, 2, W-2, H-2), radius=22, outline=(*border_col, 230), width=3)
    av_size = 140; av_x, av_y = 55, (H - av_size) // 2 - 5
    ring_glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rgd = ImageDraw.Draw(ring_glow)
    rgd.ellipse((av_x-16, av_y-16, av_x+av_size+16, av_y+av_size+16),
                outline=(*accent_strong, 210), width=20)
    ring_glow = ring_glow.filter(ImageFilter.GaussianBlur(radius=12))
    img = Image.alpha_composite(img, ring_glow)
    draw = ImageDraw.Draw(img)
    draw.ellipse((av_x-6, av_y-6, av_x+av_size+6, av_y+av_size+6), outline=(255, 255, 255), width=3)
    draw.ellipse((av_x-3, av_y-3, av_x+av_size+3, av_y+av_size+3), outline=accent, width=3)
    if avatar_bytes:
        try:
            av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((av_size, av_size), Image.LANCZOS)
            mask = Image.new("L", (av_size, av_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, av_size, av_size), fill=255)
            img.paste(av, (av_x, av_y), mask)
        except Exception: pass
    chip_text = style["chip_text"]; f_chip = get_font(11, bold=True)
    ctw = draw.textbbox((0, 0), chip_text, font=f_chip)[2] + 22; ch = 22
    cx = av_x + (av_size - ctw) // 2; cy = av_y + av_size - 8
    draw.rounded_rectangle((cx, cy, cx+ctw, cy+ch), radius=11,
                           fill=(11, 10, 18, 255), outline=(*border_col, 230), width=2)
    draw.text((cx + 11, cy + 4), chip_text, fill=border_col, font=f_chip)
    tx = av_x + av_size + 45
    draw.text((tx, 26), style["role_label"], fill=(*accent, 220), font=get_font(11, bold=True))
    draw.text((tx, 55), username[:22], fill=(255, 255, 255), font=get_font(38, bold=True))
    draw.text((tx, 110), (bio or "No bio set")[:50], fill=(180, 178, 196), font=get_font(15))
    pill_y = 158; pill_h = 28; f_pill = get_font(11, bold=True)
    ac_colors = {"ONLINE": (34, 197, 94), "IDLE": (234, 179, 8), "OFFLINE": (113, 113, 122)}
    ac_col = ac_colors.get(ac_status, ac_colors["ONLINE"])
    ac_text = f"AC-STATUS: {ac_status}"
    apw = draw.textbbox((0, 0), ac_text, font=f_pill)[2] + 42
    draw.rounded_rectangle((tx, pill_y, tx+apw, pill_y+pill_h), radius=14,
                           fill=(255, 255, 255, 15), outline=(255, 255, 255, 45), width=1)
    draw.ellipse((tx+10, pill_y+10, tx+18, pill_y+18), fill=ac_col)
    draw.text((tx+26, pill_y+7), ac_text, fill=(255, 255, 255), font=f_pill)
    r_text = f"★ {r_status}" if r_status else style["role_name"]
    rpw = draw.textbbox((0, 0), r_text, font=f_pill)[2] + 32
    rx = tx + apw + 12
    draw.rounded_rectangle((rx, pill_y, rx+rpw, pill_y+pill_h), radius=14,
                           fill=(*accent, 70), outline=(*border_col, 220), width=1)
    draw.text((rx+16, pill_y+7), r_text, fill=(255, 255, 255), font=f_pill)
    box_w, box_h = 165, 118; box_y = 60
    lx = W - box_w * 2 - 60
    draw.rounded_rectangle((lx, box_y, lx+box_w, box_y+box_h), radius=14,
                           fill=(18, 16, 26, 225), outline=(*border_col, 65), width=1)
    draw.text((lx+14, box_y+12), "LEVEL", fill=accent, font=get_font(10, bold=True))
    draw.text((lx+box_w-52, box_y+12), f"{int(level_info['progress_ratio']*100)}%",
              fill=(180, 178, 196), font=get_font(11))
    draw.text((lx+14, box_y+32), f"LVL {level_info['number']}",
              fill=(255, 255, 255), font=get_font(28, bold=True))
    draw.text((lx+14, box_y+66), level_info["name"], fill=accent, font=get_font(11))
    pb_x = lx + 14; pb_y = box_y + box_h - 18; pb_w = box_w - 28; pb_h = 8
    draw.rounded_rectangle((pb_x, pb_y, pb_x+pb_w, pb_y+pb_h), radius=4, fill=(255, 255, 255, 25))
    fw = int(pb_w * level_info["progress_ratio"])
    if fw > 0: draw.rounded_rectangle((pb_x, pb_y, pb_x+fw, pb_y+pb_h), radius=4, fill=accent)
    mx = W - box_w - 30
    draw.rounded_rectangle((mx, box_y, mx+box_w, box_y+box_h), radius=14,
                           fill=(18, 16, 26, 225), outline=(*border_col, 65), width=1)
    draw.text((mx+14, box_y+12), "MESSAGES", fill=accent, font=get_font(10, bold=True))
    draw.text((mx+14, box_y+34), f"{msg_count:,}", fill=(255, 255, 255), font=get_font(28, bold=True))
    draw.text((mx+14, box_y+80), "Sent in this group", fill=(113, 113, 122), font=get_font(11))
    draw_cute_cat(draw, W - 120, H - 105, 85)
    for _ in range(15):
        sx = random.randint(W - 220, W - 20); sy = random.randint(H - 160, H - 10)
        draw.ellipse((sx-1, sy-1, sx+1, sy+1), fill=(255, 255, 255, 180))
    out = io.BytesIO(); img.save(out, format="PNG", optimize=True)
    return out.getvalue()

# ═══════════════════════════════════════════════════════════════════════
# ROUTER
# ═══════════════════════════════════════════════════════════════════════
router = Router()

class GiveawayFlow(StatesGroup):
    waiting_title = State()
    waiting_description = State()
    waiting_prize = State()
    waiting_host = State()
    waiting_duration = State()
    waiting_rules = State()

class SndmStates(StatesGroup):
    waiting_message = State()

async def _intercept_cancel(message, state):
    if not (message.text and message.text.startswith("/")): return False
    if (message.text or "").strip().lower().startswith("/cancel"):
        await state.clear(); await message.answer(f"{ce('check')} Cancelled.")
        return True
    await message.answer(f"{ce('star')} Send response or /cancel.")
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

# ═══════════════════════════════════════════════════════════════════════
# WELCOME WITH 2 JOIN BUTTONS + VERIFY (NEW)
# ═══════════════════════════════════════════════════════════════════════
async def send_welcome_with_verify(bot, chat, grp, user, count):
    """Welcome new join with 2 join buttons + Verify (used on auto-mute groups)."""
    tpl = grp.welcome_text or DEFAULT_WELCOME
    text = render_template(tpl, member=user, chat=chat, count=count)
    text += (
        f"\n\n{ce('check')} <b>You are muted</b>\n"
        f"{ce('star')} Join BOTH channels to unmute:\n"
        f"1️⃣ @MandiP2P\n"
        f"2️⃣ Private channel\n\n"
        f"{ce('heart')} Then tap <b>Verify</b>"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Join MandiP2P", url="https://t.me/MandiP2P"),
         InlineKeyboardButton(text="📢 Join Private", url="https://t.me/+sxreBVvIsmI2YWNh")],
        [InlineKeyboardButton(text="✅ Verify — I Joined Both", callback_data="verify_join")],
    ])
    try:
        await bot.send_message(chat.id, text, reply_markup=kb)
    except Exception as e:
        print(f"Welcome send failed: {e}", flush=True)

async def send_welcome(bot, chat, grp, user, count):
    """Normal welcome (non-muted groups)."""
    tpl = grp.welcome_text or DEFAULT_WELCOME
    text = render_template(tpl, member=user, chat=chat, count=count)
    me = await bot.get_me()
    btn_text = grp.welcome_button_text or DEFAULT_WELCOME_BTN
    btn_url = grp.welcome_button_url or f"https://t.me/{me.username}?start=active_gw"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_text, url=btn_url)],
        [InlineKeyboardButton(text="Set Your Card", url=f"https://t.me/{me.username}?start=setcard")],
    ])
    try: await bot.send_message(chat.id, text, reply_markup=kb)
    except Exception: pass

@router.callback_query(F.data == "verify_join")
async def verify_join(cb: CallbackQuery):
    uid = cb.from_user.id
    chat_id = cb.message.chat.id
    all_joined, missing = await check_force_join(cb.bot, uid)
    if not all_joined:
        names = ", ".join(m["name"] for m in missing)
        return await cb.answer(f"❌ Still missing: {names}", show_alert=True)
    if await unmute_user(cb.bot, chat_id, uid):
        async with SessionLocal() as s:
            await s.execute(delete(PendingVerification).where(
                PendingVerification.group_chat_id == chat_id,
                PendingVerification.user_id == uid))
            await s.commit()
        await cb.answer("✅ Verified! You can chat now.", show_alert=True)
        try: await cb.message.delete()
        except Exception: pass
    else:
        await cb.answer("❌ Unmute failed. Ask admin.", show_alert=True)

# ═══════════════════════════════════════════════════════════════════════
# MODERATION DECORATORS (SAME — @wraps fix)
# ═══════════════════════════════════════════════════════════════════════
def _guard(func):
    @wraps(func)
    async def wrapper(message: Message, *args, **kwargs):
        if message.chat.type not in ("group", "supergroup"): return
        if not await is_admin(message):
            return await message.reply(f"{ce('check')} Admin only.")
        if not await bot_is_admin(message):
            return await message.reply(f"{ce('check')} I need admin rights.")
        return await func(message, *args, **kwargs)
    return wrapper

def _need_reply(func):
    @wraps(func)
    async def wrapper(message: Message, *args, **kwargs):
        if not message.reply_to_message:
            return await message.reply(f"{ce('check')} Reply to a message first.")
        return await func(message, *args, **kwargs)
    return wrapper

def _muted(): return ChatPermissions(can_send_messages=False)
def _full():
    return ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True,
                          can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
                          can_send_voice_notes=True, can_send_polls=True,
                          can_send_other_messages=True, can_add_web_page_previews=True)

# ═══════════════════════════════════════════════════════════════════════
# /start (SAME, force-join now checks 2 channels)
# ═══════════════════════════════════════════════════════════════════════
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    args = command.args or ""
    me = await message.bot.get_me()

    if args == "active_gw":
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                  .order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
            if not gw: return await message.answer(f"{ce('star')} <b>No active giveaway</b>")
            if await mark_expired_if_needed(gw): return await message.answer(f"{ce('black_heart3')} <b>Expired</b>")
            kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🎁 Participate", callback_data=f"gw_enter_{gw.id}")]])
            text = (f"{ce('crown')} <b>{html.escape(gw.title or '')}</b> {ce('crown')}\n\n"
                    f"{html.escape(gw.description or '')}\n\n"
                    f"{ce('ring')} <b>Prize:</b> {html.escape(gw.prize or '')}\n"
                    f"{ce('star')} <b>Host:</b> {html.escape(gw.host_username or '')}\n"
                    f"{ce('flower')} <b>Rules:</b>\n{html.escape(gw.rules or '')}\n\n"
                    f"{ce('star_eyes')} Tap <b>Participate</b>!")
            return await message.answer(text, reply_markup=kb)

    if args == "setcard":
        return await message.answer(
            f"{ce('crown')} <b>Configure Card</b>\n\n"
            f"<code>/setcard bio &lt;text&gt;</code>\n"
            f"<code>/setcard status &lt;text&gt;</code>\n"
            f"<code>/setcard ac &lt;ONLINE|OFFLINE|IDLE&gt;</code>\n"
            f"<code>/setcard avatar &lt;url&gt;</code>\n\n"
            f"{ce('check2')} <code>/card</code> — view")

    if args == "showref":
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
            return await message.answer(text)

    ref_result = None; ref_blocked = False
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
                    all_joined, missing = await check_force_join(message.bot, message.from_user.id)
                    if not all_joined:
                        ref_blocked = True
                        ref_blocked_gid = gid
                        ref_blocked_rid = rid
                        ref_blocked_missing = missing
                    else:
                        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gid, Giveaway.is_active == True))).scalar_one_or_none()
                        if gw:
                            dup = (await s.execute(select(Referral).where(
                                Referral.giveaway_id == gid, Referral.referred_id == message.from_user.id))).scalar_one_or_none()
                            if not dup:
                                s.add(Referral(giveaway_id=gid, referrer_id=rid, referred_id=message.from_user.id, verified=True))
                                ref_result = (rid, gid, gw.title, gw.required_referrals)
        await s.commit()

    if ref_blocked:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📢 Join MandiP2P", url="https://t.me/MandiP2P"),
             InlineKeyboardButton(text="📢 Join Private", url="https://t.me/+sxreBVvIsmI2YWNh")],
            [InlineKeyboardButton(text="✅ Verify Referral", callback_data=f"verify_ref_{ref_blocked_rid}_{ref_blocked_gid}")],
        ])
        return await message.answer(
            f"⚠️ <b>Join BOTH channels to complete referral</b>\n\n"
            f"{ce('star')} After joining, tap Verify.",
            reply_markup=kb)

    text = (f"{ce('crown')} <b>Welcome to {BOT_DISPLAY_NAME}</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} Giveaways · Moderation · Cards\n")
    if ref_result:
        rid, gid, title, req = ref_result
        text += (f"\n{ce('flower')} Referral counted for <b>{html.escape(title)}</b>!\n"
                 f"{ce('star')} Need <b>{req} referrals</b>.\n{ce('cat')} Use /myref.")
    if message.from_user.id == OWNER_ID:
        text += f"\n\n{ce('ring')} <b>Owner:</b> /panel"
    await message.answer(text)

@router.callback_query(F.data.startswith("verify_ref_"))
async def verify_ref(cb: CallbackQuery):
    parts = cb.data.split("_")
    if len(parts) != 4: return
    rid, gid = int(parts[2]), int(parts[3])
    all_joined, missing = await check_force_join(cb.bot, cb.from_user.id)
    if not all_joined:
        names = ", ".join(m["name"] for m in missing)
        return await cb.answer(f"❌ Still missing: {names}", show_alert=True)
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gid, Giveaway.is_active == True))).scalar_one_or_none()
        if not gw: return await cb.answer("Giveaway ended.", show_alert=True)
        dup = (await s.execute(select(Referral).where(
            Referral.giveaway_id == gid, Referral.referred_id == cb.from_user.id))).scalar_one_or_none()
        if dup: return await cb.answer("Already counted!", show_alert=True)
        s.add(Referral(giveaway_id=gid, referrer_id=rid, referred_id=cb.from_user.id, verified=True))
        await s.commit()
    await cb.answer("✅ Referral recorded!", show_alert=True)
    try: await cb.message.delete()
    except Exception: pass

# ═══════════════════════════════════════════════════════════════════════
# /help (updated with new commands)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(
            f"{ce('crown')} <b>{BOT_DISPLAY_NAME} Commands</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} <b>Giveaway</b>\n/ngst · /glist · /setmm · /rwin\n\n"
            f"{ce('star')} <b>Moderation</b>\n/mod — reply to user for panel\n"
            f"/ban /unban /kick /dban /mute /unmute /warn /warnings /warnlimit\n"
            f"/pin /unpin /del /dltm — toggle link-purge mode\n\n"
            f"{ce('heart')} <b>Management</b>\n/promote · /demote · /stag · /admins\n"
            f"/sndm — owner: send message to group\n\n"
            f"{ce('crown')} <b>Profile</b>\n/card · /setcard (PM)")
    else:
        await message.answer(f"{ce('star')} <b>PM:</b> /myref /setcard /card")

# ═══════════════════════════════════════════════════════════════════════
# /dltm — toggle link-purge (warn 3x → permamute)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("dltm"))
async def cmd_dltm(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        if not grp:
            grp = Group(chat_id=message.chat.id, title=message.chat.title); s.add(grp)
        grp.link_purge_mode = not (grp.link_purge_mode or False)
        await s.commit()
        mode_on = grp.link_purge_mode
    if mode_on:
        await message.answer(
            f"{ce('check')} <b>Link Purge Mode: ON</b>\n\n"
            f"{ce('star')} Link → deleted + Escrow reply\n"
            f"{ce('heart')} Warn 3× → permanent mute\n\n"
            f"Turn OFF: <code>/dltm</code>")
    else:
        await message.answer(
            f"{ce('black_heart3')} <b>Link Purge Mode: OFF</b>\n\n"
            f"Links silently deleted, no warns\n\n"
            f"Turn ON: <code>/dltm</code>")

# ═══════════════════════════════════════════════════════════════════════
# /sndm — owner sends message as bot (preserves premium emoji)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("sndm"))
async def cmd_sndm(message: Message, command: CommandObject = None, state: FSMContext = None):
    if message.from_user.id != OWNER_ID: return
    args = ((command.args if command else "") or "").strip()

    if args:
        # Inline text - send directly
        target = MAIN_GROUP_ID
        # Get html text with /sndm prefix stripped
        full_html = message.html_text or ""
        # Strip "/sndm " or "/sndm@bot "
        space_idx = full_html.find(" ")
        if space_idx > 0:
            content = full_html[space_idx+1:]
        else:
            content = full_html
        if not content.strip(): return await message.answer("Empty message")
        try:
            await message.bot.send_message(target, content)
            await message.answer(f"{ce('check')} Sent to group!")
        except Exception as e:
            await message.answer(f"❌ Failed: {e}")
    else:
        await state.set_state(SndmStates.waiting_message)
        await message.answer(f"{ce('star')} Send the message to post (with formatting/emoji):\n\n{ce('heart')} Next message will be sent to group")

@router.message(SndmStates.waiting_message)
async def sndm_next(message: Message, state: FSMContext):
    if message.from_user.id != OWNER_ID:
        await state.clear(); return
    await state.clear()
    try:
        await message.copy_to(MAIN_GROUP_ID)
        await message.answer(f"{ce('check')} Sent to group!")
    except Exception as e:
        await message.answer(f"❌ Failed: {e}")

# ═══════════════════════════════════════════════════════════════════════
# /mod panel (SAME)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("mod"))
async def cmd_mod(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message): return await message.answer(f"{ce('check')} Admin only.")
    if not await bot_is_admin(message): return await message.answer(f"{ce('check')} Need admin.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply to user with /mod")
    target = message.reply_to_message.from_user
    if target.id in (message.bot.id, message.from_user.id): return
    chat_id = message.chat.id; msg_id = message.reply_to_message.message_id; tid = target.id
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔨 Ban", callback_data=f"mod_ban_{tid}_{chat_id}_{msg_id}"),
         InlineKeyboardButton(text="👢 Kick", callback_data=f"mod_kick_{tid}_{chat_id}_{msg_id}")],
        [InlineKeyboardButton(text="🔇 Mute 1h", callback_data=f"mod_mute_{tid}_{chat_id}_{msg_id}"),
         InlineKeyboardButton(text="⚠️ Warn", callback_data=f"mod_warn_{tid}_{chat_id}_{msg_id}")],
        [InlineKeyboardButton(text="🗑️ Delete Msg", callback_data=f"mod_del_{tid}_{chat_id}_{msg_id}")],
        [InlineKeyboardButton(text="❌ Cancel", callback_data="mod_cancel")],
    ])
    await message.answer(f"{ce('crown')} <b>Moderation Panel</b>\n{ce('star')} {target.mention_html()}", reply_markup=kb)

@router.callback_query(F.data.startswith("mod_"))
async def mod_callback(cb: CallbackQuery):
    if cb.data == "mod_cancel":
        try: await cb.message.delete()
        except: pass
        return await cb.answer("Cancelled")
    parts = cb.data.split("_")
    if len(parts) < 5: return
    action, tid, chat_id, msg_id = parts[1], int(parts[2]), int(parts[3]), int(parts[4])
    try:
        m = await cb.bot.get_chat_member(chat_id, cb.from_user.id)
        if m.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
            return await cb.answer("❌ Admin only", show_alert=True)
    except Exception: return
    try:
        if action == "ban":
            await cb.bot.ban_chat_member(chat_id, tid)
            await cb.message.edit_text(f"{ce('check')} Banned <code>{tid}</code>")
        elif action == "kick":
            await cb.bot.ban_chat_member(chat_id, tid); await cb.bot.unban_chat_member(chat_id, tid)
            await cb.message.edit_text(f"{ce('check')} Kicked <code>{tid}</code>")
        elif action == "mute":
            await cb.bot.restrict_chat_member(chat_id, tid, permissions=_muted(),
                until_date=datetime.utcnow()+timedelta(hours=1))
            await cb.message.edit_text(f"{ce('check')} Muted 1h")
        elif action == "warn":
            async with SessionLocal() as s:
                s.add(Warning(group_chat_id=chat_id, user_id=tid, reason="Via mod panel")); await s.commit()
            await cb.message.edit_text(f"{ce('check')} Warned")
        elif action == "del":
            try: await cb.bot.delete_message(chat_id, msg_id)
            except: pass
            await cb.message.edit_text(f"{ce('check')} Deleted")
        await cb.answer("✅")
    except Exception as e: await cb.answer(f"❌ {str(e)[:80]}", show_alert=True)

# ═══════════════════════════════════════════════════════════════════════
# /setcard /card (SAME as before — abbreviated)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("setcard"))
async def cmd_setcard(message: Message, command: CommandObject = None):
    if message.chat.type != "private": return await message.answer(f"{ce('check')} Use in PM")
    args = ((command.args if command else "") or "").strip()
    uid = message.from_user.id
    if not args:
        async with SessionLocal() as s:
            card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()
        bio = (card.bio if card else None) or "—"; r_status = (card.r_status if card else None) or "—"
        ac = (card.ac_status if card else None) or "ONLINE"
        msgs = await get_user_messages(uid, None); lvl = get_level_info(msgs)
        tier = "owner" if uid == OWNER_ID else "member"
        return await message.answer(
            f"{ce('crown')} <b>Your Card</b>\n\n"
            f"{ce('heart')} Bio: {html.escape(bio)}\n{ce('star')} R-Status: {html.escape(r_status)}\n"
            f"{ce('sparkle')} AC: {html.escape(ac)}\n\n"
            f"{ce('crown')} Tier: {TIER_STYLES[tier]['role_name']}\n"
            f"LVL {lvl['number']} {lvl['name']} · {msgs} msgs\n\n"
            f"Set: <code>/setcard bio|status|ac|avatar &lt;val&gt;</code>")
    parts = args.split(maxsplit=1); sub = parts[0].lower(); val = parts[1].strip() if len(parts) > 1 else ""
    async with SessionLocal() as s:
        card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()
        if not card: card = UserCard(telegram_id=uid); s.add(card)
        if sub == "bio": card.bio = val[:500]; await s.commit(); return await message.answer(f"{ce('check')} Bio updated")
        if sub == "status": card.r_status = val[:128]; await s.commit(); return await message.answer(f"{ce('check')} R-Status updated")
        if sub == "ac":
            v = val.upper()
            if v not in ("ONLINE", "OFFLINE", "IDLE"): return await message.answer(f"{ce('check')} Must be ONLINE/OFFLINE/IDLE")
            card.ac_status = v; await s.commit(); return await message.answer(f"{ce('check')} AC updated")
        if sub == "avatar":
            if val and not val.startswith(("http://", "https://")): return await message.answer(f"{ce('check')} Bad URL")
            card.avatar_url = val or None; await s.commit(); return await message.answer(f"{ce('check')} Avatar updated")
        await message.answer(f"{ce('check')} Unknown field")

@router.message(Command("card"))
async def cmd_card(message: Message):
    uid = message.from_user.id
    await ensure_avatar(message.bot, uid)
    chat_id = message.chat.id if message.chat.type in ("group", "supergroup") else None
    tier = await get_user_role(message.bot, uid, chat_id)
    async with SessionLocal() as s:
        card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()
    msg_count = await get_user_messages(uid, chat_id); lvl = get_level_info(msg_count)
    username = f"@{message.from_user.username}" if message.from_user.username else (message.from_user.first_name or "User")
    bio = (card.bio if card else None) or "No bio set"
    ac_status = (card.ac_status if card else None) or "ONLINE"
    r_status = (card.r_status if card else None) or TIER_STYLES[tier]["role_name"]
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
        png = generate_card_png(username, bio, avatar_bytes, ac_status, r_status, lvl, msg_count, tier=tier)
        await message.answer_photo(BufferedInputFile(png, filename=f"card_{uid}.png"),
            caption=f"{ce('crown')} <b>{html.escape(username)}</b> · <b>{TIER_STYLES[tier]['role_name']}</b>\n"
                    f"{ce('star')} {msg_count} msgs · LVL {lvl['number']} {lvl['name']}")
    except Exception as e: await message.answer(f"{ce('check')} Failed: {e}")

# ═══════════════════════════════════════════════════════════════════════
# /panel (updated)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("panel"))
async def cmd_panel(message: Message):
    if message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Owner only.")
    async with SessionLocal() as s:
        u = (await s.execute(select(func.count(User.id)))).scalar() or 0
        g = (await s.execute(select(func.count(Group.id)))).scalar() or 0
        gw = (await s.execute(select(func.count(Giveaway.id)).where(Giveaway.is_active == True))).scalar() or 0
        p = (await s.execute(select(func.count(Participant.id)))).scalar() or 0
        mc = (await s.execute(select(func.coalesce(func.sum(MessageCount.count), 0)))).scalar() or 0
    await message.answer(
        f"{ce('crown')} <b>{BOT_DISPLAY_NAME} Owner Panel</b> {ce('crown')}\n\n"
        f"{ce('sparkle')} Users: <b>{u}</b> · Groups: <b>{g}</b>\n"
        f"{ce('star')} Active giveaways: <b>{gw}</b> · Participants: <b>{p}</b>\n"
        f"{ce('heart')} Total messages: <b>{mc}</b>\n\n"
        f"{ce('ring')} <b>Commands</b>\n/ngst /glist /setmm /rwin /setwin /dltm /sndm\n/swmsj /rwmsj\n\n"
        f"{ce('heart')} <b>Force-Join:</b> @MandiP2P + Private channel")

# ═══════════════════════════════════════════════════════════════════════
# /swmsj /rwmsj (SAME)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("swmsj"))
async def cmd_swmsj(message: Message, command: CommandObject = None):
    if message.from_user.id != OWNER_ID: return
    args = ((command.args if command else "") or "").strip()
    if "|" not in args: return await message.answer(f"{ce('star')} <code>/swmsj &lt;text&gt; | &lt;url&gt;</code>")
    parts = args.split("|", 1); bt = parts[0].strip()[:120]; bu = parts[1].strip()[:512]
    if not bt or not bu: return await message.answer(f"{ce('check')} Both required.")
    if bu.startswith(("t.me/", "telegram.me/")): bu = "https://" + bu
    if not bu.startswith(("http://", "https://")): return await message.answer(f"{ce('check')} Bad URL")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp: grp.welcome_button_text = bt; grp.welcome_button_url = bu; await s.commit()
    await message.answer(f"{ce('check')} Button saved")

@router.message(Command("rwmsj"))
async def cmd_rwmsj(message: Message):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp: grp.welcome_button_text = None; grp.welcome_button_url = None; await s.commit()
    await message.answer(f"{ce('check')} Button removed")

# ═══════════════════════════════════════════════════════════════════════
# /ngst (6-step flow — banner is NEW black/glow/MandiP2P)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("ngst"))
async def cmd_ngst(message: Message, state: FSMContext):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message): return await message.answer(f"{ce('check')} Admin only.")
    await state.clear()
    await state.update_data(group_chat_id=message.chat.id, admin_id=message.from_user.id)
    await state.set_state(GiveawayFlow.waiting_title)
    await message.answer(f"{ce('star')} <b>New Giveaway · 1/6 — Title</b>\n\nSend title.\n\n/cancel")

@router.message(GiveawayFlow.waiting_title)
async def gw_title(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    title = (message.text or message.caption or "").strip()[:120]
    if not title: return await message.answer(f"{ce('check')} Title required.")
    await state.update_data(title=title); await state.set_state(GiveawayFlow.waiting_description)
    await message.answer(f"{ce('star')} <b>2/6 — Description</b>\n\nSend description.\n\n/cancel")

@router.message(GiveawayFlow.waiting_description)
async def gw_desc(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    desc = (message.text or message.caption or "").strip()[:1000]
    if not desc: return await message.answer(f"{ce('check')} Required.")
    await state.update_data(description=desc); await state.set_state(GiveawayFlow.waiting_prize)
    await message.answer(f"{ce('ring')} <b>3/6 — Prize</b>\n\nExample: <i>₹100 Play Store Redeem Code</i>\n\n/cancel")

@router.message(GiveawayFlow.waiting_prize)
async def gw_prize(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    prize = (message.text or message.caption or "").strip()[:256]
    if not prize: return await message.answer(f"{ce('check')} Required.")
    await state.update_data(prize=prize); await state.set_state(GiveawayFlow.waiting_host)
    await message.answer(f"{ce('crown')} <b>4/6 — Hosted by</b>\n\nSend <i>@username</i>\n\n/cancel")

@router.message(GiveawayFlow.waiting_host)
async def gw_host(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    host = (message.text or message.caption or "").strip()[:128]
    if not host: return await message.answer(f"{ce('check')} Required.")
    if not host.startswith("@"): host = "@" + host
    await state.update_data(host=host); await state.set_state(GiveawayFlow.waiting_duration)
    await message.answer(f"⏰ <b>5/6 — Duration (hours)</b>\n\nSend number.\nSend <i>0</i> for no expiry.\n\n/cancel")

@router.message(GiveawayFlow.waiting_duration)
async def gw_duration(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    try:
        dur = int((message.text or "").strip())
        if dur < 0: raise ValueError()
    except ValueError: return await message.answer(f"{ce('check')} Send a number")
    await state.update_data(duration_hours=dur if dur > 0 else None)
    await state.set_state(GiveawayFlow.waiting_rules)
    await message.answer(f"{ce('star')} <b>6/6 — Rules</b>\n\nSend rules.\n\n/cancel")

@router.message(GiveawayFlow.waiting_rules)
async def gw_rules(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    rules = (message.text or message.caption or "").strip()[:1000] or "No specific rules."
    await state.clear()
    async with SessionLocal() as s:
        await s.execute(sql_text("UPDATE giveaways SET is_active = 0 WHERE group_chat_id = :gid AND is_active = 1"),
                        {"gid": data["group_chat_id"]})
        gw = Giveaway(group_chat_id=data["group_chat_id"], title=data["title"],
                      description=data["description"], prize=data["prize"],
                      host_username=data["host"], rules=rules,
                      required_referrals=3, duration_hours=data.get("duration_hours"),
                      is_active=True)
        s.add(gw); await s.commit()
        gw_id = gw.id; gchat = data["group_chat_id"]

    owner_username = await get_setting("owner_username", "@irelatable")
    banner_host = data["host"] if data["host"] else "@MandiP2P"
    gw_img = None
    try:
        gw_img = generate_giveaway_image(data["title"], data["prize"],
                                          host_username=banner_host,
                                          owner_username=owner_username)
        if gw_img and len(gw_img) > 500:
            from PIL import Image as PILImage
            PILImage.open(io.BytesIO(gw_img)).verify()
        else:
            gw_img = None
    except Exception as e:
        print(f"Image gen failed: {e}", flush=True)
        gw_img = None

    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="Participate", callback_data=f"gw_enter_{gw_id}",
        icon_custom_emoji_id="5222277290989218550")]])

    dur_text = f"⏰ Ends in <b>{data['duration_hours']}h</b>" if data.get("duration_hours") else "⏰ No expiry"
    caption = (
        f"🎉 <b>{fancy('GIVEAWAY')}</b> 🎉\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"👑 <b>{html.escape(data['title'])}</b>\n\n"
        f"{html.escape(data['description'])}\n\n"
        f"💍 <b>Prize:</b> {html.escape(data['prize'])}\n"
        f"👑 <b>Hosted by:</b> {html.escape(data['host'])}\n"
        f"🌟 <b>Min refs:</b> 3\n"
        f"{dur_text}\n\n"
        f"🌸 <b>Rules:</b>\n{html.escape(rules)}\n\n"
        f"🤩 Tap <b>Participate</b> below!")

    sent = False
    if gw_img:
        try:
            await message.bot.send_photo(chat_id=gchat,
                photo=BufferedInputFile(gw_img, filename=f"giveaway_{gw_id}.jpg"),
                caption=caption, reply_markup=kb)
            sent = True
        except Exception as e:
            print(f"send_photo failed: {e}", flush=True)
    if not sent:
        try:
            await message.bot.send_message(gchat, caption, reply_markup=kb)
            sent = True
        except Exception as e:
            async with SessionLocal() as s:
                g = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one()
                g.is_active = False; await s.commit()
            return await message.answer(f"{ce('check')} Failed: {e}")
    await message.answer(f"{ce('check')} Giveaway <b>#{gw_id}</b> posted!")

# ═══════════════════════════════════════════════════════════════════════
# /glist + manage + /setwin + /rwin + /setmm (SAME — abbreviated)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("glist"))
async def cmd_glist(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gws = (await s.execute(select(Giveaway).where(Giveaway.group_chat_id == message.chat.id)
                                .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
    if not gws: return await message.answer(f"{ce('star')} No giveaways.")
    text = f"{ce('crown')} <b>Giveaways</b>\n\n"
    btns = []
    for g in gws:
        st = "🟢" if g.is_active else "🔴"
        text += f"{st} <b>#{g.id}</b> · {html.escape(g.title or '')}\n"
        if g.winner_username: text += f"  👑 @{g.winner_username}\n"
        btns.append([InlineKeyboardButton(text=f"⚙️ Manage #{g.id}", callback_data=f"gw_manage_{g.id}")])
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))

@router.callback_query(F.data.startswith("gw_manage_"))
async def gw_manage(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found")
        pc = (await s.execute(select(func.count(Participant.id)).where(Participant.giveaway_id == gw_id))).scalar() or 0
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Participants", callback_data=f"gw_parts_{gw_id}")],
        [InlineKeyboardButton(text="🎲 Random", callback_data=f"gw_random_{gw_id}"),
         InlineKeyboardButton(text="🛑 End", callback_data=f"gw_end_{gw_id}")],
        [InlineKeyboardButton(text="↩️ Back", callback_data="gw_list_back")],
    ])
    try: await cb.message.edit_text(f"{ce('sparkle')} <b>#{gw_id}</b>\n🏷 {html.escape(gw.title or '')}\n👥 {pc} parts", reply_markup=kb)
    except: await cb.message.answer(f"#{gw_id}", reply_markup=kb)
    await cb.answer()

@router.callback_query(F.data == "gw_list_back")
async def gw_list_back(cb: CallbackQuery):
    async with SessionLocal() as s:
        gws = (await s.execute(select(Giveaway).where(Giveaway.group_chat_id == cb.message.chat.id)
                                .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
    btns = [[InlineKeyboardButton(text=f"⚙️ #{g.id}", callback_data=f"gw_manage_{g.id}")] for g in gws]
    try: await cb.message.edit_text(f"{ce('crown')} <b>Giveaways</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))
    except: pass
    await cb.answer()

@router.callback_query(F.data.startswith("gw_parts_"))
async def gw_parts(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        parts = (await s.execute(select(Participant).where(Participant.giveaway_id == gw_id).limit(30))).scalars().all()
        if not parts: return await cb.answer("No participants", show_alert=True)
        uids = [p.user_id for p in parts]
        users = {}
        for u in (await s.execute(select(User).where(User.telegram_id.in_(uids)))).scalars().all():
            users[u.telegram_id] = u
    text = f"{ce('star')} <b>Participants ({len(parts)})</b>\n\n"
    btns = []
    for p in parts:
        u = users.get(p.user_id)
        name = html.escape(u.first_name or str(p.user_id)) if u else str(p.user_id)
        text += f"• {name} — <b>{p.referral_count}</b> refs\n"
        btns.append([InlineKeyboardButton(text=f"❌ Remove {name}", callback_data=f"gw_remp_{p.id}")])
    btns.append([InlineKeyboardButton(text="↩️ Back", callback_data=f"gw_manage_{gw_id}")])
    await cb.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))
    await cb.answer()

@router.callback_query(F.data.startswith("gw_remp_"))
async def gw_remp(cb: CallbackQuery):
    pid = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        await s.execute(delete(Participant).where(Participant.id == pid)); await s.commit()
    await cb.answer("✅ Removed", show_alert=True)
    try: await cb.message.delete()
    except: pass

@router.callback_query(F.data.startswith("gw_random_"))
async def gw_random(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active: return await cb.answer("Not active", show_alert=True)
        parts = (await s.execute(select(Participant).where(Participant.giveaway_id == gw_id))).scalars().all()
        eligible = []
        for p in parts:
            refs = (await s.execute(select(func.count(Referral.id)).where(
                Referral.giveaway_id == gw_id, Referral.referrer_id == p.user_id))).scalar() or 0
            if refs >= gw.required_referrals: eligible.append(p)
        if not eligible: return await cb.answer("No eligible", show_alert=True)
        w = random.choice(eligible)
        s.add(Winner(giveaway_id=gw_id, user_id=w.user_id, is_random=True))
        gw.is_active = False; gw.ended_at = datetime.utcnow(); await s.commit()
        wuid = w.user_id; gtitle = gw.title; gprize = gw.prize; gchat = gw.group_chat_id
    await cb.answer("✅ Winner selected!")
    await cb.message.answer(f"{ce('crown')} Winner: <code>{wuid}</code>")
    try: await cb.bot.send_message(wuid, f"{ce('crown')} <b>Congrats!</b> Won {html.escape(gtitle or '')}!\n{gprize}")
    except: pass
    try: await cb.bot.send_message(gchat, f"{ce('crown')} <b>Winner Selected!</b>")
    except: pass

@router.callback_query(F.data.startswith("gw_end_"))
async def gw_end(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if gw: gw.is_active = False; gw.ended_at = datetime.utcnow(); await s.commit()
    await cb.answer("Ended")
    try: await cb.message.edit_text(f"🔴 #{gw_id} ended")
    except: pass

@router.message(Command("setwin"))
async def cmd_setwin(message: Message, command: CommandObject = None):
    if message.from_user.id != OWNER_ID: return
    if message.chat.type != "private":
        try: await message.delete()
        except: pass
        return
    args = ((command.args if command else "") or "").strip().split()
    if not args: return await message.answer(f"{ce('star')} <code>/setwin @username</code>")
    username = args[0].lstrip("@")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                              .order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No active giveaway")
        gw.winner_username = username; await s.commit()
        gw_id = gw.id; gw_title = gw.title
    await message.answer(f"{ce('check')} Winner set\n#{gw_id} · {html.escape(gw_title or '')}\n🏆 @{html.escape(username)}")

@router.message(Command("rwin"))
async def cmd_rwin(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(
            Giveaway.group_chat_id == message.chat.id, Giveaway.winner_username != None,
        ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No winner set")
        if await mark_expired_if_needed(gw): return await message.answer(f"{ce('black_heart3')} Expired")
        username = gw.winner_username; title = gw.title or "Giveaway"
        prize = gw.prize or "Reward"; host = gw.host_username or "@admin"
    announcer = message.from_user.mention_html()
    text = (f"{ce('star_eyes')} <b>{fancy('WINNER WINNER')}</b> {ce('star_eyes')}\n\n"
            f"{ce('crown')} <b>Congratulations</b> @{html.escape(username)}!\n\n"
            f"{ce('sparkle')} <b>Giveaway:</b> {html.escape(title)}\n"
            f"{ce('ring')} <b>Prize:</b> {html.escape(prize)}\n"
            f"{ce('crown')} <b>Hosted by:</b> {html.escape(host)}\n"
            f"{ce('star')} <b>Announced by:</b> {announcer}\n\n"
            f"{ce('heart')} <b>DM {html.escape(host)} to claim!</b>")
    await message.answer(text)

@router.message(Command("setmm"))
async def cmd_setmm(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    args = ((command.args if command else "") or "").strip().split()
    if not args: return await message.answer(f"{ce('star')} <code>/setmm &lt;n&gt;</code>")
    try: n = int(args[0])
    except: return await message.answer(f"{ce('check')} Number required")
    if n < 0: return await message.answer(f"{ce('check')} Must be ≥0")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(
            Giveaway.group_chat_id == message.chat.id, Giveaway.is_active == True,
        ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No active giveaway")
        old = gw.required_referrals; gw.required_referrals = n; await s.commit()
    await message.answer(f"{ce('check')} Min: {old} → {n}")

# ═══════════════════════════════════════════════════════════════════════
# /promote /demote /stag /admins (SAME)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("promote", "promotion"))
async def cmd_promote(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply to member")
    t = message.reply_to_message.from_user
    if t.id in (message.bot.id, message.from_user.id): return
    try:
        await message.bot.promote_chat_member(chat_id=message.chat.id, user_id=t.id,
            can_manage_chat=True, can_delete_messages=True, can_manage_video_chats=True,
            can_restrict_members=True, can_promote_members=True, can_change_info=True,
            can_invite_users=True, can_pin_messages=True)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('crown')} Promoted {t.mention_html()}")

@router.message(Command("demote"))
async def cmd_demote(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply to admin")
    t = message.reply_to_message.from_user
    if t.id == message.bot.id: return
    try:
        await message.bot.promote_chat_member(chat_id=message.chat.id, user_id=t.id,
            can_manage_chat=False, can_delete_messages=False, can_manage_video_chats=False,
            can_restrict_members=False, can_promote_members=False, can_change_info=False,
            can_invite_users=False, can_pin_messages=False)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Demoted")

@router.message(Command("stag"))
async def cmd_stag(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply + /stag text")
    text = ((command.args if command else "") or "").strip()
    if not text: return await message.answer(f"{ce('star')} Text required")
    await message.answer(f"{text}\n\n{message.reply_to_message.from_user.mention_html()}")

@router.message(Command("admins", "adminlist"))
async def cmd_admins(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    try: admins = await message.bot.get_chat_administrators(message.chat.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    text = f"{ce('crown')} <b>Admins</b>\n\n"
    for a in admins:
        role = "👑" if a.status == ChatMemberStatus.CREATOR else "🛡"
        text += f"{role} {a.user.mention_html()}\n"
    await message.reply(text)

# ═══════════════════════════════════════════════════════════════════════
# WELCOME/LEAVE + AUTO-MUTE ON JOIN (NEW LOGIC)
# ═══════════════════════════════════════════════════════════════════════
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

        if joined and event.chat.id == MAIN_GROUP_ID and grp.auto_mute_on_join:
            # NEW: Auto-mute on join + welcome with verify buttons
            if await bot_is_admin(event):
                if await mute_user(event.bot, event.chat.id, user.id):
                    # Track pending verification
                    await s.execute(
                        sql_text("INSERT OR IGNORE INTO pending_verifications (group_chat_id, user_id, created_at) VALUES (:gid, :uid, :ts)"),
                        {"gid": event.chat.id, "uid": user.id, "ts": datetime.utcnow()})
                    await s.commit()
                    try: cnt = await event.bot.get_chat_member_count(event.chat.id)
                    except: cnt = 0
                    await send_welcome_with_verify(event.bot, event.chat, grp, user, cnt)
                else:
                    # Mute failed - send normal welcome
                    try: cnt = await event.bot.get_chat_member_count(event.chat.id)
                    except: cnt = 0
                    await send_welcome(event.bot, event.chat, grp, user, cnt)
            else:
                try: cnt = await event.bot.get_chat_member_count(event.chat.id)
                except: cnt = 0
                await send_welcome(event.bot, event.chat, grp, user, cnt)
        elif joined and grp.welcome_on:
            try: cnt = await event.bot.get_chat_member_count(event.chat.id)
            except: cnt = 0
            await send_welcome(event.bot, event.chat, grp, user, cnt)
        elif left and grp.leave_on:
            tpl = grp.leave_text or DEFAULT_LEAVE
            try: cnt = await event.bot.get_chat_member_count(event.chat.id)
            except: cnt = 0
            try: await event.bot.send_message(event.chat.id, render_template(tpl, member=user, chat=event.chat, count=cnt))
            except: pass
        await s.commit()

# ═══════════════════════════════════════════════════════════════════════
# MODERATION COMMANDS (SAME — @wraps fix)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("ban"))
@_guard
@_need_reply
async def cmd_ban(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user; r = (command.args if command else None) or None
    try: await message.bot.ban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"❌ {e}")
    async with SessionLocal() as s:
        s.add(ModLog(group_chat_id=message.chat.id, admin_id=message.from_user.id,
                     target_id=t.id, action="ban", reason=r)); await s.commit()
    await message.answer(f"{ce('check')} Banned {t.mention_html()}")

@router.message(Command("unban"))
@_guard
async def cmd_unban(message: Message, command: CommandObject = None):
    args = ((command.args if command else "") or "").split()
    if not args and not message.reply_to_message: return await message.reply("Usage: /unban <id>")
    uid = int(args[0]) if args else message.reply_to_message.from_user.id
    try: await message.bot.unban_chat_member(message.chat.id, uid)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Unbanned")

@router.message(Command("kick"))
@_guard
@_need_reply
async def cmd_kick(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    try:
        await message.bot.ban_chat_member(message.chat.id, t.id)
        await message.bot.unban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Kicked {t.mention_html()}")

@router.message(Command("dban"))
@_guard
@_need_reply
async def cmd_dban(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    try: await message.reply_to_message.delete()
    except: pass
    try: await message.bot.ban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Deleted + banned")

@router.message(Command("mute"))
@_guard
@_need_reply
async def cmd_mute(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    args = ((command.args if command else "") or "").split()
    dur = parse_duration(args[0]) if args else 86400
    if not dur: dur = 86400
    until = datetime.utcnow() + timedelta(seconds=dur)
    try: await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_muted(), until_date=until)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Muted for {dur}s")

@router.message(Command("unmute"))
@_guard
@_need_reply
async def cmd_unmute(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    try: await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_full())
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Unmuted {t.mention_html()}")

@router.message(Command("warn"))
@_guard
@_need_reply
async def cmd_warn(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user; r = command.args if command else None
    async with SessionLocal() as s:
        s.add(Warning(group_chat_id=message.chat.id, user_id=t.id, reason=r)); await s.flush()
        cnt = len((await s.execute(select(Warning).where(
            Warning.group_chat_id == message.chat.id, Warning.user_id == t.id))).scalars().all())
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
            await message.answer(f"{ce('crown')} Auto-{action} executed")
        except Exception as e: await message.answer(f"Auto-action failed: {e}")

@router.message(Command("warnings"))
async def cmd_warnings(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    t = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    async with SessionLocal() as s:
        rows = (await s.execute(select(Warning).where(
            Warning.group_chat_id == message.chat.id, Warning.user_id == t.id))).scalars().all()
    if not rows: return await message.reply(f"{ce('check')} No warnings")
    text = f"{ce('star')} <b>Warnings for {t.mention_html()}</b>\n\n"
    for i, w in enumerate(rows, 1): text += f"{i}. {w.reason or '—'}\n"
    await message.reply(text)

@router.message(Command("resetwarns"))
@_guard
@_need_reply
async def cmd_resetwarns(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    async with SessionLocal() as s:
        await s.execute(delete(Warning).where(
            Warning.group_chat_id == message.chat.id, Warning.user_id == t.id)); await s.commit()
    await message.answer(f"{ce('check')} Warnings reset")

@router.message(Command("warnlimit"))
@_guard
async def cmd_warnlimit(message: Message, command: CommandObject = None):
    args = ((command.args if command else "") or "").split()
    if not args: return await message.answer("Usage: /warnlimit <n> [kick|ban|mute]")
    limit = int(args[0]); action = args[1] if len(args) > 1 else "kick"
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        if not grp:
            grp = Group(chat_id=message.chat.id, title=message.chat.title); s.add(grp)
        grp.warn_limit = limit; grp.warn_action = action; await s.commit()
    await message.answer(f"{ce('check')} Limit {limit}, action {action}")

@router.message(Command("pin"))
@_guard
@_need_reply
async def cmd_pin(message: Message, command: CommandObject = None):
    try: await message.bot.pin_chat_message(message.chat.id, message.reply_to_message.message_id)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Pinned")

@router.message(Command("unpin"))
@_guard
@_need_reply
async def cmd_unpin(message: Message, command: CommandObject = None):
    try: await message.bot.unpin_chat_message(message.chat.id, message.reply_to_message.message_id)
    except Exception as e: return await message.reply(f"❌ {e}")
    await message.answer(f"{ce('check')} Unpinned")

@router.message(Command("del"))
@_guard
@_need_reply
async def cmd_del(message: Message, command: CommandObject = None):
    try: await message.reply_to_message.delete(); await message.delete()
    except: pass

# ═══════════════════════════════════════════════════════════════════════
# /myref + participate flow (SAME, force-join updated to 2 channels)
# ═══════════════════════════════════════════════════════════════════════
@router.message(Command("myref"))
async def my_ref_list(message: Message):
    if message.chat.type != "private": return await message.answer(f"{ce('star')} Use /myref in PM")
    me = await message.bot.get_me()
    async with SessionLocal() as s:
        gws = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
        if not gws: return await message.answer(f"{ce('star')} No active giveaways")
        text = f"{ce('star')} <b>Your Referral Links</b>\n\n"
        for g in gws:
            refs = (await s.execute(select(func.count(Referral.id)).where(
                Referral.giveaway_id == g.id, Referral.referrer_id == message.from_user.id))).scalar() or 0
            link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
            text += (f"{ce('crown')} <b>#{g.id} {html.escape(g.title or '')}</b>\n"
                     f"  {ce('sparkle')} {refs}/{g.required_referrals}\n  <code>{link}</code>\n\n")
        await message.answer(text)

@router.callback_query(F.data.startswith("gw_enter_"))
async def gw_enter(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1]); uid = cb.from_user.id
    me = await cb.bot.get_me()
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active: return await cb.answer("Ended", show_alert=True)
        if await mark_expired_if_needed(gw): return await cb.answer("Expired", show_alert=True)
        existing = (await s.execute(select(Participant).where(
            Participant.giveaway_id == gw_id, Participant.user_id == uid))).scalar_one_or_none()
        if existing: return await cb.answer("✅ Already in", show_alert=True)
        all_joined, missing = await check_force_join(cb.bot, uid)
        if not all_joined:
            await cb.answer("❌ Join both channels!", show_alert=True)
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="📢 Join MandiP2P", url="https://t.me/MandiP2P"),
                     InlineKeyboardButton(text="📢 Join Private", url="https://t.me/+sxreBVvIsmI2YWNh")],
                    [InlineKeyboardButton(text="✅ Verify", callback_data=f"gw_verify_{gw_id}")],
                ])
                await cb.bot.send_message(uid, f"{ce('check')} <b>Join both channels first</b>", reply_markup=kb)
            except: pass
            return
        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == uid))).scalar() or 0
        if refs < gw.required_referrals:
            await cb.answer(f"❌ Need {gw.required_referrals} refs, have {refs}\nOpen @{me.username}", show_alert=True)
            try:
                await cb.bot.send_message(uid,
                    f"{ce('star_eyes')} <b>Incomplete referrals</b>\n\n"
                    f"{ce('sparkle')} Need: <b>{gw.required_referrals}</b>\n"
                    f"{ce('check2')} Have: <b>{refs}</b>\n\n"
                    f"{ce('heart')} Open <b>@{me.username}</b> in PM, use /myref")
            except: pass
            return
        s.add(Participant(giveaway_id=gw_id, user_id=uid, referral_count=refs))
        await s.commit()
        try:
            await cb.bot.send_message(OWNER_ID,
                f"{ce('crown')} <b>New Participant</b>\n\n"
                f"{ce('sparkle')} #{gw_id} · {html.escape(gw.title or '')}\n"
                f"{ce('ring')} {html.escape(gw.prize or '')}\n"
                f"{ce('star')} {cb.from_user.mention_html()}\n"
                f"{ce('heart')} Refs: {refs}")
        except: pass
    await cb.answer("🎉 You're in!")

@router.callback_query(F.data.startswith("gw_verify_"))
async def gw_verify(cb: CallbackQuery):
    all_joined, missing = await check_force_join(cb.bot, cb.from_user.id)
    if not all_joined:
        return await cb.answer("❌ Still missing", show_alert=True)
    await cb.answer("✅ Verified! Tap Participate", show_alert=True)
    try: await cb.message.delete()
    except: pass

# ═══════════════════════════════════════════════════════════════════════
# LINK/FORWARD AUTO-DELETE + ESCROW REPLY + /dltm WARN MODE (NEW)
# ═══════════════════════════════════════════════════════════════════════
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def on_link_or_forward(message: Message):
    # Skip commands
    if message.text and message.text.startswith("/"): return
    if message.from_user and message.from_user.is_bot: return
    if not message.from_user: return

    # Detect forward
    is_forward = bool(getattr(message, "forward_origin", None)) or bool(message.forward_date)
    text = message.text or message.caption or ""
    has_link = bool(LINK_PATTERN.search(text)) if text else False

    if not is_forward and not has_link: return

    # Bot must be admin
    me = await message.bot.get_me()
    try:
        m = await message.bot.get_chat_member(message.chat.id, me.id)
        if m.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
            return
    except: return

    # Get group settings
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        purge_mode = bool(grp.link_purge_mode) if grp else False

    # Delete the message
    try: await message.delete()
    except: pass

    # Reply with Escrow message (only for links, not plain forwards)
    if has_link:
        try:
            await message.answer(ESCROW_REPLY, disable_web_page_preview=True)
        except: pass

    # If purge mode ON: warn + count → permanent mute at 3
    if purge_mode and has_link and message.from_user.id != OWNER_ID:
        async with SessionLocal() as s:
            lw = (await s.execute(select(LinkWarn).where(
                LinkWarn.group_chat_id == message.chat.id,
                LinkWarn.user_id == message.from_user.id))).scalar_one_or_none()
            if not lw:
                lw = LinkWarn(group_chat_id=message.chat.id, user_id=message.from_user.id, count=1)
                s.add(lw)
            else:
                lw.count += 1
            await s.commit()
            count = lw.count
            already_muted = lw.permanently_muted
        if count >= 3 and not already_muted:
            # Permanent mute
            try:
                await message.bot.restrict_chat_member(message.chat.id, message.from_user.id,
                    permissions=ChatPermissions(can_send_messages=False))
                async with SessionLocal() as s:
                    lw = (await s.execute(select(LinkWarn).where(
                        LinkWarn.group_chat_id == message.chat.id,
                        LinkWarn.user_id == message.from_user.id))).scalar_one_or_none()
                    if lw: lw.permanently_muted = True; await s.commit()
                await message.answer(
                    f"{ce('black_heart3')} <b>Permanently muted</b> — 3 link violations\n"
                    f"{ce('star')} {message.from_user.mention_html()}\n"
                    f"{ce('heart')} Admin can /unmute to restore.")
            except Exception as e:
                print(f"Perma-mute failed: {e}", flush=True)
        elif count < 3:
            await message.answer(
                f"{ce('star')} <b>Link Warning {count}/3</b>\n"
                f"{ce('heart')} {message.from_user.mention_html()}\n"
                f"⚠️ 3 links = permanent mute!")

# ═══════════════════════════════════════════════════════════════════════
# @admin mention (SAME)
# ═══════════════════════════════════════════════════════════════════════
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def on_admin_mention(message: Message):
    if not message.text: return
    if message.text.startswith("/"): return
    if "@admin" not in message.text.lower(): return
    try: await message.reply(f"{ce('check')} <b>Sent to admins!</b>\n\n{ce('heart')} An admin will respond.")
    except: pass
    try:
        admins = await message.bot.get_chat_administrators(message.chat.id)
        for a in admins:
            if a.user.id == message.bot.id or a.user.is_bot: continue
            try:
                await message.bot.send_message(a.user.id,
                    f"{ce('star')} <b>@admin mention</b> in {html.escape(message.chat.title or 'group')}\n\n"
                    f"{ce('crown')} From: {message.from_user.mention_html()}\n"
                    f"{ce('heart')} {html.escape(message.text[:200])}")
            except: pass
    except: pass

# ═══════════════════════════════════════════════════════════════════════
# MESSAGE COUNTER (LAST)
# ═══════════════════════════════════════════════════════════════════════
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def count_message(message: Message):
    if message.text and message.text.startswith("/"): return
    if message.from_user and message.from_user.is_bot: return
    if not message.from_user: return
    async with SessionLocal() as s:
        counter = (await s.execute(select(MessageCount).where(
            MessageCount.group_chat_id == message.chat.id,
            MessageCount.user_id == message.from_user.id))).scalar_one_or_none()
        if counter: counter.count += 1
        else: s.add(MessageCount(group_chat_id=message.chat.id, user_id=message.from_user.id, count=1))
        await s.commit()

# ═══════════════════════════════════════════════════════════════════════
# WEB APP + LIVE DASHBOARD
# ═══════════════════════════════════════════════════════════════════════
web = FastAPI(title=f"{BOT_DISPLAY_NAME} Bot")

def _esc(x): return html.escape(str(x or ""))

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
        users = (await s.execute(select(User).order_by(User.created_at.desc()).limit(200))).scalars().all()
        ref_counts = dict((await s.execute(select(Referral.referrer_id, func.count(Referral.id))
                                           .group_by(Referral.referrer_id))).all())
        msg_counts = dict((await s.execute(select(MessageCount.user_id, func.sum(MessageCount.count))
                                           .group_by(MessageCount.user_id))).all())

    gw_html = '<div class="grid">' + ''.join(
        f'<div class="card"><div class="tag">#{g.id}</div>'
        f'<h3>{_esc(g.title)}</h3>'
        f'<div class="prize">💰 {_esc(g.prize or "?")}</div>'
        f'<div class="meta">👑 {_esc(g.host_username or "—")}</div>'
        f'<div class="meta">🔗 {g.required_referrals} refs</div></div>'
        for g in active_gw
    ) + '</div>' if active_gw else '<div class="empty">No active giveaways.</div>'

    uhtml = ('<table><thead><tr><th>Name</th><th>Referrals</th><th>Messages</th><th>Level</th></tr></thead><tbody>'
             + ''.join(
                 f'<tr><td><b>{_esc(u.first_name or "—")}</b></td>'
                 f'<td>{ref_counts.get(u.telegram_id, 0)}</td>'
                 f'<td>{msg_counts.get(u.telegram_id, 0) or 0}</td>'
                 f'<td>LVL {get_level_info(msg_counts.get(u.telegram_id, 0) or 0)["number"]} '
                 f'{get_level_info(msg_counts.get(u.telegram_id, 0) or 0)["name"]}</td></tr>'
                 for u in users
             ) + '</tbody></table>'
             if users else '<div class="empty">No members yet.</div>')

    page = (template.replace("__TOTAL_USERS__", str(total_users))
            .replace("__TOTAL_GROUPS__", str(total_groups))
            .replace("__ACTIVE_GIVEAWAYS__", str(len(active_gw)))
            .replace("__TOTAL_PARTICIPANTS__", str(total_parts))
            .replace("__GIVEAWAYS_HTML__", gw_html)
            .replace("__USERS_HTML__", uhtml))

    # NEW: Live dashboard auto-refresh (5s)
    live_js = """
    <div id="live-badge" style="position:fixed;top:16px;right:16px;background:rgba(16,185,129,.15);border:1px solid #10b981;color:#10b981;padding:8px 14px;border-radius:999px;font-size:12px;font-weight:600;z-index:9999;font-family:sans-serif;">
      <span style="display:inline-block;width:8px;height:8px;background:#10b981;border-radius:50%;margin-right:6px;box-shadow:0 0 8px #10b981;"></span>
      LIVE · <span id="live-time">--:--:--</span>
    </div>
    <script>
    function updateLive() {
      fetch('/api/stats').then(r => r.json()).then(d => {
        const stats = document.querySelectorAll('.stat h2');
        if (stats[0]) stats[0].textContent = d.users;
        if (stats[1]) stats[1].textContent = d.groups;
        if (stats[2]) stats[2].textContent = d.giveaways;
        if (stats[3]) stats[3].textContent = d.participants;
        const timeEl = document.getElementById('live-time');
        if (timeEl) timeEl.textContent = new Date().toLocaleTimeString();
      }).catch(e => {});
    }
    updateLive();
    setInterval(updateLive, 5000);
    </script>
    """
    page = page.replace("</body>", live_js + "</body>")
    return HTMLResponse(page)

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

# ═══════════════════════════════════════════════════════════════════════
# MAIN STARTUP (SAME sequence)
# ═══════════════════════════════════════════════════════════════════════
async def main():
    print("═" * 60, flush=True)
    print(f"🚀 Starting {BOT_DISPLAY_NAME} Bot v6", flush=True)
    print(f"   PORT: {WEB_PORT} · OWNER: {OWNER_ID}", flush=True)
    print(f"   Main group: {MAIN_GROUP_ID}", flush=True)
    print(f"   Force-join: {[c['name'] for c in FORCE_JOIN_CHANNELS]}", flush=True)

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
        print(f"✅ Bot: @{me.username} (display: {BOT_DISPLAY_NAME})", flush=True)
    except Exception as e:
        print(f"❌ Bot invalid: {e}", flush=True); server_task.cancel(); raise SystemExit(1)

    dp = Dispatcher(); dp.include_router(router)
    print("🔄 Polling...", flush=True)
    try:
        await dp.start_polling(bot)
    finally:
        print("🛑 Shutdown", flush=True); server_task.cancel()
        try: await server_task
        except: pass

if __name__ == "__main__":
    asyncio.run(main())
