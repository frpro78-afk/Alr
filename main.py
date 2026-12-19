"""
Premium Telegram Bot — v5 (Neon Giveaway Banner + Dynamic Prize Theme)
======================================================================
- Neon stacked GIVEAWAY banner (reference style) with dynamic prize logo/colors
- Moderation fixed (@wraps) + /mod button panel
- 3-tier role cards + cute cartoon + message levels
- @shiikasta force-join, owner DM notify, /glist manage, @admin mention, duration
"""
import asyncio, html, io, math, os, random, re
from datetime import datetime, timedelta
from functools import wraps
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

REQUIRED_CHANNELS = ["@shiikasta"]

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
    "flower":"5225223860350037409","sparkle":"5222453522087309309",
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

# ═════════════════════════════════════════════════════════════════════════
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

def make_participate_button(gw_id):
    try: return InlineKeyboardButton(text="Participate", callback_data=f"gw_enter_{gw_id}",
                                     icon_custom_emoji_id="5222277290989218550")
    except Exception: return InlineKeyboardButton(text="🎁 Participate", callback_data=f"gw_enter_{gw_id}")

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

class ForceJoinChannel(Base):
    __tablename__ = "force_join"
    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, unique=True, nullable=False)
    title = Column(String(256)); username = Column(String(64))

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

async def check_required_channels(bot, user_id):
    any_checked = False
    for ch in REQUIRED_CHANNELS:
        joined, checked = await user_in_channel(bot, ch, user_id)
        if checked: any_checked = True
        if checked and not joined:
            return (False, True)
    return (True, any_checked)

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

async def is_giveaway_expired(gw) -> bool:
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
# FONTS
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

# ═════════════════════════════════════════════════════════════════════════
# DYNAMIC PRIZE THEME DETECTOR + ICONS
# ═════════════════════════════════════════════════════════════════════════
def detect_prize_theme(prize: str) -> dict:
    p = (prize or "").lower()
    # Theme tuple: key, primary_rgb, secondary_rgb, badge_label, icon_type
    if any(k in p for k in ("play store", "google play", "gplay", "playstore")):
        return {"key":"playstore","primary":(0,230,140),"secondary":(255,200,40),
                "badge":"GOOGLE PLAY CODE","icon":"playstore"}
    if any(k in p for k in ("amazon", "amzn")):
        return {"key":"amazon","primary":(255,153,0),"secondary":(255,210,120),
                "badge":"AMAZON VOUCHER","icon":"amazon"}
    if any(k in p for k in ("iphone", "apple", "ipad", "macbook", "airpods")):
        return {"key":"apple","primary":(220,225,235),"secondary":(160,170,190),
                "badge":"APPLE GIVEAWAY","icon":"apple"}
    if any(k in p for k in ("paytm",)):
        return {"key":"paytm","primary":(0,180,240),"secondary":(120,220,255),
                "badge":"PAYTM CASH","icon":"cash"}
    if any(k in p for k in ("phonepe", "phone pe")):
        return {"key":"phonepe","primary":(95,65,225),"secondary":(180,150,255),
                "badge":"PHONEPE CASH","icon":"cash"}
    if any(k in p for k in ("gpay", "google pay")):
        return {"key":"gpay","primary":(66,133,244),"secondary":(234,67,53),
                "badge":"GPAY REWARD","icon":"cash"}
    if any(k in p for k in ("free fire", "freefire", "pubg", "bgmi", "uc", "diamond", "gaming", "game", "valorant", "cod")):
        return {"key":"gaming","primary":(255,70,120),"secondary":(255,200,80),
                "badge":"GAMING REWARD","icon":"gaming"}
    if any(k in p for k in ("netflix",)):
        return {"key":"netflix","primary":(229,9,20),"secondary":(255,120,120),
                "badge":"NETFLIX PREMIUM","icon":"star"}
    if any(k in p for k in ("spotify",)):
        return {"key":"spotify","primary":(30,215,96),"secondary":(140,255,180),
                "badge":"SPOTIFY PREMIUM","icon":"star"}
    if any(k in p for k in ("flipkart",)):
        return {"key":"flipkart","primary":(255,200,0),"secondary":(40,120,255),
                "badge":"FLIPKART VOUCHER","icon":"star"}
    if any(k in p for k in ("cash", "upi", "redeem", "voucher", "₹", "rs.", "rs ", "inr", "pay")):
        return {"key":"cash","primary":(0,220,255),"secondary":(255,215,100),
                "badge":"CASH / REDEEM","icon":"cash"}
    # Default neon cyan like reference
    return {"key":"default","primary":(80,200,255),"secondary":(0,140,255),
            "badge":"EXCLUSIVE REWARD","icon":"gift"}

def draw_icon(draw, x, y, s, icon_type, primary):
    """Draw a small procedural logo/icon at (x,y) size s."""
    cx, cy = x + s/2, y + s/2
    if icon_type == "playstore":
        # Rounded dark tile
        draw.rounded_rectangle((x, y, x+s, y+s), radius=int(s*0.22), fill=(12,18,24), outline=primary, width=2)
        # 4 color triangle
        p1 = (x+s*0.30, y+s*0.18)
        p2 = (x+s*0.30, y+s*0.82)
        p3 = (x+s*0.82, y+s*0.50)
        # Blue left
        draw.polygon([p1, p2, (x+s*0.55, y+s*0.50)], fill=(0,180,255))
        # Green top
        draw.polygon([p1, (x+s*0.70, y+s*0.32), p3, (x+s*0.55, y+s*0.50)], fill=(0,230,120))
        # Yellow right
        draw.polygon([(x+s*0.70, y+s*0.32), p3, (x+s*0.70, y+s*0.68)], fill=(255,210,40))
        # Red bottom
        draw.polygon([p2, (x+s*0.70, y+s*0.68), p3, (x+s*0.55, y+s*0.50)], fill=(255,70,70))
    elif icon_type == "amazon":
        draw.rounded_rectangle((x, y, x+s, y+s), radius=int(s*0.2), fill=(18,14,10), outline=primary, width=2)
        f = get_font(int(s*0.42), True)
        draw.text((x+s*0.14, y+s*0.16), "a", fill=(255,255,255), font=f)
        # Smile arc
        try:
            draw.arc((x+s*0.2, y+s*0.42, x+s*0.8, y+s*0.78), start=20, end=160, fill=(255,153,0), width=4)
            # Arrow tip
            draw.polygon([(x+s*0.74, y+s*0.66), (x+s*0.86, y+s*0.62), (x+s*0.78, y+s*0.74)], fill=(255,153,0))
        except Exception: pass
    elif icon_type == "apple":
        # Apple silhouette
        draw.ellipse((x+s*0.18, y+s*0.30, x+s*0.82, y+s*0.88), fill=(230,235,245))
        # Bite
        draw.ellipse((x+s*0.68, y+s*0.42, x+s*0.92, y+s*0.66), fill=(10,12,18))
        # Leaf
        draw.polygon([(x+s*0.52, y+s*0.28), (x+s*0.66, y+s*0.12), (x+s*0.70, y+s*0.26)], fill=(120,220,160))
    elif icon_type == "gaming":
        draw.rounded_rectangle((x, y, x+s, y+s), radius=int(s*0.2), fill=(20,10,26), outline=primary, width=2)
        # Diamond
        pts = [(cx, y+s*0.14), (x+s*0.82, cy), (cx, y+s*0.86), (x+s*0.18, cy)]
        draw.polygon(pts, fill=(255,90,150), outline=(255,220,120))
        draw.polygon([(cx, y+s*0.14), (x+s*0.82, cy), (cx, cy)], fill=(255,160,200))
    elif icon_type == "cash":
        draw.ellipse((x+s*0.08, y+s*0.08, x+s*0.92, y+s*0.92), fill=(255,205,60), outline=(255,240,180), width=3)
        draw.ellipse((x+s*0.20, y+s*0.20, x+s*0.80, y+s*0.80), outline=(200,150,20), width=2)
        f = get_font(int(s*0.42), True)
        draw.text((x+s*0.30, y+s*0.22), "₹", fill=(90,60,0), font=f)
    elif icon_type == "star":
        draw.rounded_rectangle((x, y, x+s, y+s), radius=int(s*0.2), fill=(18,12,24), outline=primary, width=2)
        pts = []
        for i in range(10):
            ang = -math.pi/2 + i * math.pi/5
            r = s*0.38 if i % 2 == 0 else s*0.16
            pts.append((cx + r*math.cos(ang), cy + r*math.sin(ang)))
        draw.polygon(pts, fill=(255,220,100))
    else:  # gift
        draw.rounded_rectangle((x+s*0.14, y+s*0.34, x+s*0.86, y+s*0.86), radius=6, fill=(255,80,140), outline=primary, width=2)
        draw.rectangle((x+s*0.44, y+s*0.20, x+s*0.56, y+s*0.86), fill=(255,220,120))
        draw.rectangle((x+s*0.14, y+s*0.44, x+s*0.86, y+s*0.54), fill=(255,220,120))
        # Bow
        draw.ellipse((x+s*0.20, y+s*0.06, x+s*0.48, y+s*0.30), outline=(255,220,120), width=3)
        draw.ellipse((x+s*0.52, y+s*0.06, x+s*0.80, y+s*0.30), outline=(255,220,120), width=3)

# ═════════════════════════════════════════════════════════════════════════
# NEON GIVEAWAY BANNER (Reference-style + Dynamic Prize)
# ═════════════════════════════════════════════════════════════════════════
def _glow_text(base_img, draw, text, x, y, font, fill, glow_rgb, stroke_rgb=None, stroke_w=4):
    from PIL import Image, ImageDraw, ImageFilter
    # Glow layer
    glow = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.text((x, y), text, font=font, fill=(*glow_rgb, 255), stroke_width=stroke_w+4, stroke_fill=(*glow_rgb, 255))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=18))
    # Double glow for depth
    glow2 = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    gd2 = ImageDraw.Draw(glow2)
    gd2.text((x, y), text, font=font, fill=(*glow_rgb, 200), stroke_width=stroke_w+2, stroke_fill=(*glow_rgb, 200))
    glow2 = glow2.filter(ImageFilter.GaussianBlur(radius=6))
    base_img.alpha_composite(glow)
    base_img.alpha_composite(glow2)
    # Crisp text
    draw.text((x, y), text, font=font, fill=fill,
              stroke_width=stroke_w, stroke_fill=stroke_rgb or glow_rgb)

def _center_text_x(draw, text, font):
    bbox = draw.textbbox((0, 0), text, font=font)
    return (bbox[2] - bbox[0]) / 2

def generate_giveaway_image(title, prize, host_username="@shiikasta", owner_username="@irelatable"):
    """Reference-style neon banner with dynamic prize theme."""
    from PIL import Image, ImageDraw, ImageFilter
    W, H = 1280, 720
    theme = detect_prize_theme(prize)
    prim = theme["primary"]
    sec = theme["secondary"]

    # Base dark background
    img = Image.new("RGBA", (W, H), (2, 4, 8, 255))

    # Radial center glow (cyan/theme)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((W*0.15, H*0.08, W*0.85, H*0.95), fill=(*prim, 55))
    gd.ellipse((W*0.30, H*0.20, W*0.70, H*0.85), fill=(*sec, 40))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=140))
    img = Image.alpha_composite(img, glow)
    draw = ImageDraw.Draw(img)

    # Subtle particles / stars
    rnd = random.Random(77)
    for _ in range(110):
        sx, sy = rnd.randint(0, W), rnd.randint(0, H)
        sr = rnd.randint(1, 2)
        alpha = rnd.randint(70, 210)
        draw.ellipse((sx-sr, sy-sr, sx+sr, sy+sr), fill=(210, 240, 255, alpha))

    # Light flare — top right
    flare = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd = ImageDraw.Draw(flare)
    fx, fy = int(W*0.77), int(H*0.24)
    fd.ellipse((fx-90, fy-90, fx+90, fy+90), fill=(*prim, 150))
    fd.line((fx-140, fy, fx+140, fy), fill=(220, 250, 255, 200), width=3)
    fd.line((fx, fy-100, fx, fy+100), fill=(220, 250, 255, 200), width=3)
    flare = flare.filter(ImageFilter.GaussianBlur(radius=10))
    img = Image.alpha_composite(img, flare)

    # Light flare — bottom left
    flare2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fd2 = ImageDraw.Draw(flare2)
    fx2, fy2 = int(W*0.20), int(H*0.68)
    fd2.ellipse((fx2-70, fy2-70, fx2+70, fy2+70), fill=(*prim, 130))
    fd2.line((fx2-100, fy2, fx2+100, fy2), fill=(220, 250, 255, 180), width=2)
    flare2 = flare2.filter(ImageFilter.GaussianBlur(radius=8))
    img = Image.alpha_composite(img, flare2)
    draw = ImageDraw.Draw(img)

    # ── Top pill: ✦ EXCLUSIVE GIVEAWAY ✦ ──
    f_top = get_font(26, True)
    top_text = "✦  EXCLUSIVE GIVEAWAY  ✦"
    tw = _center_text_x(draw, top_text, f_top)
    px = W/2 - tw - 28
    py = 42
    pill_w = tw*2 + 56
    pill_h = 52
    draw.rounded_rectangle((px, py, px+pill_w, py+pill_h), radius=26,
                           fill=(6, 14, 22, 230), outline=(*prim, 200), width=2)
    draw.text((W/2 - tw, py+10), top_text, font=f_top, fill=(200, 240, 255), stroke_width=1, stroke_fill=(*prim, 255))

    # ── Prize badge with icon (below top pill) ──
    badge_text = theme["badge"]
    f_badge = get_font(20, True)
    btw = _center_text_x(draw, badge_text, f_badge)
    icon_s = 34
    total_w = icon_s + 14 + btw*2
    bx = int(W/2 - total_w/2)
    by = 112
    draw.rounded_rectangle((bx-14, by-8, bx+total_w+14, by+icon_s+8), radius=20,
                           fill=(8, 16, 26, 235), outline=(*sec, 220), width=2)
    draw_icon(draw, bx, by, icon_s, theme["icon"], prim)
    draw.text((bx + icon_s + 14, by + 3), badge_text, font=f_badge, fill=(230, 250, 255),
              stroke_width=1, stroke_fill=(*prim, 255))

    # ── 3 stacked GIVEAWAY lines ──
    f_big = get_font(118, True)
    word = "GIVEAWAY"
    wt_w = _center_text_x(draw, word, f_big)
    wx = W/2 - wt_w
    ys = [175, 300, 425]
    for idx, y in enumerate(ys):
        # Slight size taper for depth? Reference is same size, tight stack
        _glow_text(img, draw, word, wx, y, f_big,
                   fill=(248, 252, 255), glow_rgb=prim, stroke_rgb=(0, 90, 170), stroke_w=5)
        draw = ImageDraw.Draw(img)

    # ── Host pills: BY @shiikasta  •  OWNER @irelatable ──
    f_h = get_font(22, True)
    host_display = f"BY {host_username}"
    owner_display = f"OWNER {owner_username}"
    hw = _center_text_x(draw, host_display, f_h)*2 + 40
    ow = _center_text_x(draw, owner_display, f_h)*2 + 40
    gap = 30
    total_mid = hw + gap + ow
    start_x = W/2 - total_mid/2
    hy = 575
    # Host pill
    draw.rounded_rectangle((start_x, hy, start_x+hw, hy+46), radius=23,
                           fill=(6, 14, 22, 230), outline=(*prim, 200), width=2)
    draw.text((start_x + 20, hy+10), host_display, font=f_h, fill=(210, 245, 255))
    # Star separator
    star_x = start_x + hw + 6
    draw.text((star_x, hy+8), "✦", font=get_font(26, True), fill=(*prim, 255))
    # Owner pill
    ox = start_x + hw + gap
    draw.rounded_rectangle((ox, hy, ox+ow, hy+46), radius=23,
                           fill=(6, 14, 22, 230), outline=(*sec, 220), width=2)
    draw.text((ox + 20, hy+10), owner_display, font=f_h, fill=(255, 240, 210))

    # ── Bottom pill: ✦ ENTER NOW • JOIN THE EVENT ✦ ──
    f_bot = get_font(26, True)
    bot_text = "✦  ENTER NOW  •  JOIN THE EVENT  ✦"
    btw2 = _center_text_x(draw, bot_text, f_bot)
    bpx = W/2 - btw2 - 28
    bpy = 645
    bpw = btw2*2 + 56
    bph = 52
    draw.rounded_rectangle((bpx, bpy, bpx+bpw, bpy+bph), radius=26,
                           fill=(6, 14, 22, 240), outline=(*prim, 240), width=3)
    draw.text((W/2 - btw2, bpy+10), bot_text, font=f_bot, fill=(230, 250, 255),
              stroke_width=1, stroke_fill=(*prim, 255))

    # Corner sparkle
    for cx, cy, r in [(W-80, H-60, 16), (60, 60, 10)]:
        pts = []
        for i in range(8):
            ang = i * math.pi/4
            rr = r if i % 2 == 0 else r*0.35
            pts.append((cx + rr*math.cos(ang), cy + rr*math.sin(ang)))
        draw.polygon(pts, fill=(220, 235, 245, 220))

    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()

# ═════════════════════════════════════════════════════════════════════════
# CUTE CAT + CARD
# ═════════════════════════════════════════════════════════════════════════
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
    chip_text = style["chip_text"]; f_chip = get_font(11, True)
    ctw = draw.textbbox((0, 0), chip_text, font=f_chip)[2] + 22; ch = 22
    cx = av_x + (av_size - ctw) // 2; cy = av_y + av_size - 8
    draw.rounded_rectangle((cx, cy, cx+ctw, cy+ch), radius=11,
                           fill=(11, 10, 18, 255), outline=(*border_col, 230), width=2)
    draw.text((cx + 11, cy + 4), chip_text, fill=border_col, font=f_chip)
    tx = av_x + av_size + 45
    draw.text((tx, 26), style["role_label"], fill=(*accent, 220), font=get_font(11, True))
    draw.text((tx, 55), username[:22], fill=(255, 255, 255), font=get_font(38, True))
    draw.text((tx, 110), (bio or "No bio set")[:50], fill=(180, 178, 196), font=get_font(15))
    pill_y = 158; pill_h = 28; f_pill = get_font(11, True)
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
    draw.text((lx+14, box_y+12), "LEVEL", fill=accent, font=get_font(10, True))
    draw.text((lx+box_w-52, box_y+12), f"{int(level_info['progress_ratio']*100)}%",
              fill=(180, 178, 196), font=get_font(11))
    draw.text((lx+14, box_y+32), f"LVL {level_info['number']}",
              fill=(255, 255, 255), font=get_font(28, True))
    draw.text((lx+14, box_y+66), level_info["name"], fill=accent, font=get_font(11))
    pb_x = lx + 14; pb_y = box_y + box_h - 18; pb_w = box_w - 28; pb_h = 8
    draw.rounded_rectangle((pb_x, pb_y, pb_x+pb_w, pb_y+pb_h), radius=4, fill=(255, 255, 255, 25))
    fw = int(pb_w * level_info["progress_ratio"])
    if fw > 0: draw.rounded_rectangle((pb_x, pb_y, pb_x+fw, pb_y+pb_h), radius=4, fill=accent)
    mx = W - box_w - 30
    draw.rounded_rectangle((mx, box_y, mx+box_w, box_y+box_h), radius=14,
                           fill=(18, 16, 26, 225), outline=(*border_col, 65), width=1)
    draw.text((mx+14, box_y+12), "MESSAGES", fill=accent, font=get_font(10, True))
    draw.text((mx+14, box_y+34), f"{msg_count:,}", fill=(255, 255, 255), font=get_font(28, True))
    draw.text((mx+14, box_y+80), "Sent in this group", fill=(113, 113, 122), font=get_font(11))
    draw_cute_cat(draw, W - 120, H - 105, 85)
    for _ in range(15):
        sx = random.randint(W - 220, W - 20); sy = random.randint(H - 160, H - 10)
        draw.ellipse((sx-1, sy-1, sx+1, sy+1), fill=(255, 255, 255, 180))
    out = io.BytesIO(); img.save(out, format="PNG", optimize=True)
    return out.getvalue()

# ═════════════════════════════════════════════════════════════════════════
router = Router()

class GiveawayFlow(StatesGroup):
    waiting_title = State()
    waiting_description = State()
    waiting_prize = State()
    waiting_host = State()
    waiting_duration = State()
    waiting_rules = State()

async def _intercept_cancel(message, state):
    if not (message.text and message.text.startswith("/")): return False
    if (message.text or "").strip().lower().startswith("/cancel"):
        await state.clear(); await message.answer(f"{ce('check')} Cancelled.")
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

# ═════════════════════════════════════════════════════════════════════════
# MODERATION DECORATORS (FIXED)
# ═════════════════════════════════════════════════════════════════════════
def _guard(func):
    @wraps(func)
    async def wrapper(message: Message, *args, **kwargs):
        if message.chat.type not in ("group", "supergroup"): return
        if not await is_admin(message):
            return await message.reply(f"{ce('check')} Admin only.")
        if not await bot_is_admin(message):
            return await message.reply(
                f"{ce('check')} <b>I need admin rights.</b>\n\n"
                f"{ce('star')} Give me: Ban, Delete, Pin, Restrict permissions."
            )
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

# ═════════════════════════════════════════════════════════════════════════
# /start
# ═════════════════════════════════════════════════════════════════════════
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    args = command.args or ""
    me = await message.bot.get_me()

    if args == "active_gw":
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                                  .order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
            if not gw: return await message.answer(f"{ce('star')} <b>No active giveaway</b>\n\n{ce('flower')} Stay tuned!")
            if await mark_expired_if_needed(gw): return await message.answer(f"{ce('black_heart3')} <b>Giveaway expired!</b>")
            kb = InlineKeyboardMarkup(inline_keyboard=[[make_participate_button(gw.id)]])
            text = (f"{ce('crown')} <b>{html.escape(gw.title or '')}</b> {ce('crown')}\n\n"
                    f"{html.escape(gw.description or '')}\n\n"
                    f"{ce('ring')} <b>Prize:</b> {html.escape(gw.prize or '')}\n"
                    f"{ce('star')} <b>Host:</b> {html.escape(gw.host_username or '')}\n"
                    f"{ce('sparkle')} <b>Min refs:</b> {gw.required_referrals}\n"
                    f"{ce('flower')} <b>Rules:</b>\n{html.escape(gw.rules or '')}\n\n"
                    f"{ce('star_eyes')} Tap <b>Participate</b>!")
            return await message.answer(text, reply_markup=kb)

    if args == "setcard":
        return await message.answer(
            f"{ce('crown')} <b>Configure Profile Card</b> {ce('crown')}\n\n"
            f"{ce('heart')} <code>/setcard bio &lt;text&gt;</code>\n"
            f"{ce('star')} <code>/setcard status &lt;text&gt;</code>\n"
            f"{ce('sparkle')} <code>/setcard ac &lt;ONLINE|OFFLINE|IDLE&gt;</code>\n"
            f"{ce('lipstick')} <code>/setcard avatar &lt;url&gt;</code>\n\n"
            f"{ce('check2')} <code>/card</code> — view your card"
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
                         f"  {ce('sparkle')} {refs}/{g.required_referrals}\n  <code>{link}</code>\n\n")
            return await message.answer(text)

    ref_result = None; ref_blocked = None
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
                    joined, checked = await check_required_channels(message.bot, message.from_user.id)
                    if checked and not joined:
                        ref_blocked = (rid, gid)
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
        rid, gid = ref_blocked
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📢 Join @shiikasta", url="https://t.me/shiikasta")],
            [InlineKeyboardButton(text="✅ Verify", callback_data=f"verify_ref_{rid}_{gid}")],
        ])
        return await message.answer(
            f"⚠️ <b>Join Required</b>\n\n{ce('star')} To complete the referral, join <b>@shiikasta</b>.\n\n{ce('heart')} After joining, tap <b>Verify</b>.",
            reply_markup=kb)

    text = (f"{ce('crown')} <b>Welcome to Premium Bot</b> {ce('crown')}\n\n{ce('sparkle')} Giveaways · Group Management · Profile Cards\n")
    if ref_result:
        rid, gid, title, req = ref_result
        text += (f"\n{ce('flower')} Referral for <b>{html.escape(title)}</b> (#{gid})! ✅\n"
                 f"{ce('star')} Need <b>{req} referrals</b>.\n{ce('cat')} Use /myref.")
    if message.from_user.id == OWNER_ID:
        text += f"\n\n{ce('ring')} <b>Owner:</b> /panel"
    await message.answer(text)

@router.callback_query(F.data.startswith("verify_ref_"))
async def verify_ref(cb: CallbackQuery):
    parts = cb.data.split("_")
    if len(parts) != 4: return
    rid, gid = int(parts[2]), int(parts[3])
    uid = cb.from_user.id
    joined, checked = await check_required_channels(cb.bot, uid)
    if checked and not joined:
        return await cb.answer("❌ Still not joined. Join @shiikasta!", show_alert=True)
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gid, Giveaway.is_active == True))).scalar_one_or_none()
        if not gw: return await cb.answer("Giveaway ended.", show_alert=True)
        dup = (await s.execute(select(Referral).where(
            Referral.giveaway_id == gid, Referral.referred_id == uid))).scalar_one_or_none()
        if dup: return await cb.answer("Already counted!", show_alert=True)
        s.add(Referral(giveaway_id=gid, referrer_id=rid, referred_id=uid, verified=True))
        await s.commit()
    await cb.answer("✅ Referral recorded!", show_alert=True)
    try: await cb.message.delete()
    except Exception: pass

# ═════════════════════════════════════════════════════════════════════════
# /help
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(
            f"{ce('crown')} <b>Group Commands</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} <b>Giveaway</b>\n/ngst · /glist · /setmm · /rwin\n\n"
            f"{ce('star')} <b>Moderation</b>\n/mod — reply to user for button panel\n"
            f"/ban · /unban · /kick · /dban · /mute · /unmute · /warn · /warnings\n"
            f"/warnlimit · /resetwarns · /pin · /unpin · /del\n\n"
            f"{ce('heart')} <b>Management</b>\n/promote or /promotion · /demote · /stag · /admins\n\n"
            f"{ce('crown')} <b>Profile</b>\n/card · /setcard (PM)"
        )
    else:
        await message.answer(
            f"{ce('star')} <b>PM Commands</b>\n\n"
            f"{ce('heart')} /myref — referral links\n"
            f"{ce('crown')} /setcard — profile card\n"
            f"{ce('sparkle')} /card — view your card"
        )

# ═════════════════════════════════════════════════════════════════════════
# /mod BUTTON PANEL
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("mod"))
async def cmd_mod(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message):
        return await message.answer(f"{ce('check')} Admin only.")
    if not await bot_is_admin(message):
        return await message.answer(f"{ce('check')} <b>I need admin rights</b>\n\n{ce('star')} Add me as admin with: Ban, Delete, Pin, Restrict.")
    if not message.reply_to_message:
        return await message.answer(f"{ce('check')} Reply to a user's message with /mod")

    target = message.reply_to_message.from_user
    if target.id == message.bot.id: return await message.answer(f"{ce('check')} Can't moderate myself.")
    if target.id == message.from_user.id: return await message.answer(f"{ce('check')} Can't moderate yourself.")

    chat_id = message.chat.id
    msg_id = message.reply_to_message.message_id
    tid = target.id

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔨 Ban", callback_data=f"mod_ban_{tid}_{chat_id}_{msg_id}"),
         InlineKeyboardButton(text="👢 Kick", callback_data=f"mod_kick_{tid}_{chat_id}_{msg_id}")],
        [InlineKeyboardButton(text="🔇 Mute 1h", callback_data=f"mod_mute_{tid}_{chat_id}_{msg_id}"),
         InlineKeyboardButton(text="⚠️ Warn", callback_data=f"mod_warn_{tid}_{chat_id}_{msg_id}")],
        [InlineKeyboardButton(text="🗑️ Delete Msg", callback_data=f"mod_del_{tid}_{chat_id}_{msg_id}")],
        [InlineKeyboardButton(text="❌ Cancel", callback_data="mod_cancel")],
    ])
    await message.answer(
        f"{ce('crown')} <b>Moderation Panel</b>\n\n"
        f"{ce('star')} Target: {target.mention_html()}\n"
        f"{ce('heart')} Choose an action:",
        reply_markup=kb)

@router.callback_query(F.data.startswith("mod_"))
async def mod_callback(cb: CallbackQuery):
    if cb.data == "mod_cancel":
        try: await cb.message.delete()
        except Exception: pass
        return await cb.answer("Cancelled")

    parts = cb.data.split("_")
    if len(parts) < 5: return await cb.answer("Invalid", show_alert=True)
    action, tid, chat_id, msg_id = parts[1], int(parts[2]), int(parts[3]), int(parts[4])

    try:
        m = await cb.bot.get_chat_member(chat_id, cb.from_user.id)
        if m.status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
            return await cb.answer("❌ Admin only", show_alert=True)
    except Exception:
        return await cb.answer("❌ Permission check failed", show_alert=True)

    try:
        if action == "ban":
            await cb.bot.ban_chat_member(chat_id, tid)
            await cb.message.edit_text(f"{ce('check')} <b>Banned</b>\n{ce('star')} <code>{tid}</code>\n{ce('crown')} By {cb.from_user.mention_html()}")
        elif action == "kick":
            await cb.bot.ban_chat_member(chat_id, tid)
            await cb.bot.unban_chat_member(chat_id, tid)
            await cb.message.edit_text(f"{ce('check')} <b>Kicked</b>\n{ce('star')} <code>{tid}</code>")
        elif action == "mute":
            until = datetime.utcnow() + timedelta(hours=1)
            await cb.bot.restrict_chat_member(chat_id, tid, permissions=_muted(), until_date=until)
            await cb.message.edit_text(f"{ce('check')} <b>Muted 1 hour</b>\n{ce('star')} <code>{tid}</code>")
        elif action == "warn":
            async with SessionLocal() as s:
                s.add(Warning(group_chat_id=chat_id, user_id=tid, reason="Via mod panel"))
                await s.commit()
            await cb.message.edit_text(f"{ce('check')} <b>Warned</b>\n{ce('star')} <code>{tid}</code>")
        elif action == "del":
            try: await cb.bot.delete_message(chat_id, msg_id)
            except Exception: pass
            await cb.message.edit_text(f"{ce('check')} <b>Message deleted</b>")
        await cb.answer("✅ Done")
    except Exception as e:
        await cb.answer(f"❌ Failed: {str(e)[:100]}", show_alert=True)

# ═════════════════════════════════════════════════════════════════════════
# /setcard + /card
# ═════════════════════════════════════════════════════════════════════════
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
        total_msgs = await get_user_messages(uid, None)
        lvl = get_level_info(total_msgs)
        tier = "owner" if uid == OWNER_ID else "member"
        return await message.answer(
            f"{ce('crown')} <b>Your Card Settings</b> {ce('crown')}\n\n"
            f"{ce('heart')} <b>Bio:</b> {html.escape(bio)}\n"
            f"{ce('star')} <b>R-Status:</b> {html.escape(r_status)}\n"
            f"{ce('sparkle')} <b>AC-Status:</b> {html.escape(ac_status)}\n\n"
            f"{ce('crown')} <b>Tier:</b> {TIER_STYLES[tier]['role_name']}\n"
            f"{ce('star2')} <b>Level:</b> LVL {lvl['number']} {lvl['name']}\n"
            f"{ce('sparkle')} <b>Messages:</b> {total_msgs} · {lvl['progress_text']}\n\n"
            f"<b>Set:</b> <code>/setcard bio|status|ac|avatar &lt;value&gt;</code>")
    parts = args.split(maxsplit=1)
    sub = parts[0].lower(); val = parts[1].strip() if len(parts) > 1 else ""
    async with SessionLocal() as s:
        card = (await s.execute(select(UserCard).where(UserCard.telegram_id == uid))).scalar_one_or_none()
        if not card: card = UserCard(telegram_id=uid); s.add(card)
        if sub == "bio": card.bio = val[:500]; await s.commit(); return await message.answer(f"{ce('check')} Bio updated.")
        if sub == "status": card.r_status = val[:128]; await s.commit(); return await message.answer(f"{ce('check')} R-Status: <b>{html.escape(val[:128])}</b>")
        if sub == "ac":
            v = val.upper()
            if v not in ("ONLINE", "OFFLINE", "IDLE"): return await message.answer(f"{ce('check')} Must be ONLINE/OFFLINE/IDLE.")
            card.ac_status = v; await s.commit(); return await message.answer(f"{ce('check')} AC-Status: <b>{v}</b>")
        if sub == "avatar":
            if val and not val.startswith(("http://", "https://")): return await message.answer(f"{ce('check')} URL must start with http/https.")
            card.avatar_url = val or None; await s.commit(); return await message.answer(f"{ce('check')} Avatar URL updated.")
        await message.answer(f"{ce('check')} Unknown field.")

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
    username = f"@{message.from_user.username}" if message.from_user.username else (message.from_user.first_name or "User")
    bio = (card.bio if card else None) or "No bio set"
    ac_status = (card.ac_status if card else None) or "ONLINE"
    custom_r = (card.r_status if card else None)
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
        png = generate_card_png(username, bio, avatar_bytes, ac_status, r_status, lvl, msg_count, tier=tier)
        style = TIER_STYLES[tier]
        caption = (f"{ce('crown')} <b>{html.escape(username)}</b> · <b>{style['role_name']}</b>\n"
                   f"{ce('star')} {msg_count} messages · LVL {lvl['number']} {lvl['name']}")
        await message.answer_photo(BufferedInputFile(png, filename=f"card_{uid}.png"), caption=caption)
    except Exception as e:
        await message.answer(f"{ce('check')} Card failed: <code>{html.escape(str(e))}</code>")

# ═════════════════════════════════════════════════════════════════════════
# /panel
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("panel"))
async def cmd_panel(message: Message):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    async with SessionLocal() as s:
        u = (await s.execute(select(func.count(User.id)))).scalar() or 0
        g = (await s.execute(select(func.count(Group.id)))).scalar() or 0
        gw = (await s.execute(select(func.count(Giveaway.id)).where(Giveaway.is_active == True))).scalar() or 0
        p = (await s.execute(select(func.count(Participant.id)))).scalar() or 0
        mc = (await s.execute(select(func.coalesce(func.sum(MessageCount.count), 0)))).scalar() or 0
    await message.answer(
        f"{ce('crown')} <b>Owner Panel</b> {ce('crown')}\n\n"
        f"{ce('sparkle')} Users: <b>{u}</b> · Groups: <b>{g}</b>\n"
        f"{ce('star')} Active: <b>{gw}</b> · Participants: <b>{p}</b>\n"
        f"{ce('heart')} Total messages: <b>{mc}</b>\n\n"
        f"{ce('ring')} <b>Giveaway</b>: /ngst · /glist · /setmm · /rwin\n"
        f"{ce('star')} <b>DM</b>: /setwin @username\n"
        f"{ce('heart')} <b>Welcome</b>: /swmsj · /rwmsj\n"
        f"{ce('crown')} <b>Force-Join</b>: /setchannel · /addforcejoin · /listforcejoin")

# ═════════════════════════════════════════════════════════════════════════
# FORCE-JOIN + SWMSJ
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("setchannel", "addforcejoin"))
async def cmd_addforcejoin(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args: return await message.answer(f"{ce('star')} <code>/{command.command} &lt;@username|chat_id&gt;</code>")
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
    await message.answer(f"{ce('check')} Channel: <b>{html.escape(chat.title or str(chat.id))}</b>")

@router.message(Command("removeforcejoin"))
async def cmd_removefj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer(f"{ce('star')} <code>/removeforcejoin &lt;chat_id&gt;</code>")
    async with SessionLocal() as s:
        await s.execute(delete(ForceJoinChannel).where(ForceJoinChannel.chat_id == int(args[0]))); await s.commit()
    await message.answer(f"{ce('check')} Removed.")

@router.message(Command("listforcejoin"))
async def cmd_listfj(message: Message):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        rows = (await s.execute(select(ForceJoinChannel))).scalars().all()
    lines = [f"• <b>{html.escape(r.title or '')}</b> (<code>{r.chat_id}</code>)" for r in rows]
    await message.answer(f"{ce('crown')} <b>Force-Join Channels</b>\n\n" + ("\n".join(lines) if lines else "Empty."))

@router.message(Command("swmsj"))
async def cmd_swmsj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if "|" not in args: return await message.answer(f"{ce('star')} <code>/swmsj &lt;text&gt; | &lt;url&gt;</code>")
    parts = args.split("|", 1)
    btn_text = parts[0].strip()[:120]; btn_url = parts[1].strip()[:512]
    if not btn_text or not btn_url: return await message.answer(f"{ce('check')} Both required.")
    if btn_url.startswith(("t.me/", "telegram.me/")): btn_url = "https://" + btn_url
    if not btn_url.startswith(("http://", "https://")): return await message.answer(f"{ce('check')} Bad URL")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp: grp.welcome_button_text = btn_text; grp.welcome_button_url = btn_url; await s.commit()
    await message.answer(f"{ce('check')} Button: <b>{html.escape(btn_text)}</b> → {html.escape(btn_url)}")

@router.message(Command("rwmsj"))
async def cmd_rwmsj(message: Message):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp: grp.welcome_button_text = None; grp.welcome_button_url = None; await s.commit()
    await message.answer(f"{ce('check')} Button removed.")

# ═════════════════════════════════════════════════════════════════════════
# /ngst — 6-step flow with NEON BANNER
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("ngst"))
async def cmd_ngst(message: Message, state: FSMContext):
    if message.chat.type not in ("group", "supergroup"): return await message.answer(f"{ce('star')} Use /ngst in group.")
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
    await message.answer(f"⏰ <b>5/6 — Duration (hours)</b>\n\nSend number (e.g. <i>24</i>).\nSend <i>0</i> for no expiry.\n\n/cancel")

@router.message(GiveawayFlow.waiting_duration)
async def gw_duration(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id") or message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    try:
        dur = int((message.text or "").strip())
        if dur < 0: raise ValueError()
    except ValueError:
        return await message.answer(f"{ce('check')} Send a number (0 = no expiry).")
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
    # Determine host handle for banner: use set host or @shiikasta
    banner_host = data["host"] if data["host"] else "@shiikasta"
    try:
        gw_img = generate_giveaway_image(data["title"], data["prize"],
                                          host_username=banner_host,
                                          owner_username=owner_username)
    except Exception as e:
        print(f"Giveaway image gen failed: {e}", flush=True)
        gw_img = None

    kb = InlineKeyboardMarkup(inline_keyboard=[[make_participate_button(gw_id)]])
    dur_text = f"⏰ Ends in <b>{data['duration_hours']}h</b>" if data.get("duration_hours") else "⏰ No expiry"
    caption = (
        f"{ce('star_eyes')} <b>{fancy('GIVEAWAY')}</b> {ce('star_eyes')}\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"{ce('crown')} <b>{html.escape(data['title'])}</b>\n\n"
        f"{html.escape(data['description'])}\n\n"
        f"{ce('ring')} <b>Prize:</b> {html.escape(data['prize'])}\n"
        f"{ce('crown')} <b>Hosted by:</b> {html.escape(data['host'])}\n"
        f"{ce('sparkle')} <b>Min refs:</b> 3\n"
        f"{dur_text}\n\n"
        f"{ce('flower')} <b>Rules:</b>\n{html.escape(rules)}\n\n"
        f"{ce('star_eyes')} Tap <b>Participate</b> below!"
    )
    try:
        if gw_img:
            await message.bot.send_photo(
                chat_id=gchat,
                photo=BufferedInputFile(gw_img, filename=f"giveaway_{gw_id}.png"),
                caption=caption,
                reply_markup=kb,
            )
        else:
            await message.bot.send_message(gchat, caption, reply_markup=kb)
    except Exception as e:
        async with SessionLocal() as s:
            g = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one()
            g.is_active = False; await s.commit()
        return await message.answer(f"{ce('check')} Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Giveaway <b>#{gw_id}</b> posted!")

# ═════════════════════════════════════════════════════════════════════════
# /glist + manage + /setwin + /rwin + /setmm
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("glist"))
async def cmd_glist(message: Message):
    if message.chat.type not in ("group", "supergroup"): return await message.answer(f"{ce('star')} Use /glist in group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gws = (await s.execute(select(Giveaway).where(Giveaway.group_chat_id == message.chat.id)
                                .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
    if not gws: return await message.answer(f"{ce('star')} No giveaways. Use /ngst.")
    text = f"{ce('crown')} <b>Giveaways</b> {ce('crown')}\n\n"
    buttons = []
    for g in gws:
        status = "🟢" if g.is_active else "🔴"
        text += f"{status} <b>#{g.id}</b> · {html.escape(g.title or '')}\n"
        if g.duration_hours and g.is_active:
            expiry = g.created_at + timedelta(hours=g.duration_hours)
            text += f"  ⏰ Ends: {expiry.strftime('%b %d, %H:%M')}\n"
        if g.winner_username: text += f"  👑 Winner: @{g.winner_username}\n"
        text += "\n"
        buttons.append([InlineKeyboardButton(text=f"⚙️ Manage #{g.id}", callback_data=f"gw_manage_{g.id}")])
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))

@router.callback_query(F.data.startswith("gw_manage_"))
async def gw_manage(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found.", show_alert=True)
        pc = (await s.execute(select(func.count(Participant.id)).where(Participant.giveaway_id == gw_id))).scalar() or 0
    text = (f"{ce('sparkle')} <b>Manage #{gw_id}</b>\n\n"
            f"🏷 {html.escape(gw.title or '')}\n"
            f"💰 {html.escape(gw.prize or '')}\n"
            f"👥 Participants: <b>{pc}</b>\n"
            f"{'🟢 Active' if gw.is_active else '🔴 Ended'}\n")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Participants", callback_data=f"gw_parts_{gw_id}")],
        [InlineKeyboardButton(text="🎲 Random Winner", callback_data=f"gw_random_{gw_id}"),
         InlineKeyboardButton(text="🛑 End", callback_data=f"gw_end_{gw_id}")],
        [InlineKeyboardButton(text="↩️ Back", callback_data="gw_list_back")],
    ])
    try: await cb.message.edit_text(text, reply_markup=kb)
    except Exception: await cb.message.answer(text, reply_markup=kb)
    await cb.answer()

@router.callback_query(F.data == "gw_list_back")
async def gw_list_back(cb: CallbackQuery):
    async with SessionLocal() as s:
        gws = (await s.execute(select(Giveaway).where(Giveaway.group_chat_id == cb.message.chat.id)
                                .order_by(Giveaway.id.desc()).limit(10))).scalars().all()
    text = f"{ce('crown')} <b>Giveaways</b> {ce('crown')}\n\n"
    buttons = []
    for g in gws:
        status = "🟢" if g.is_active else "🔴"
        text += f"{status} <b>#{g.id}</b> · {html.escape(g.title or '')}\n\n"
        buttons.append([InlineKeyboardButton(text=f"⚙️ Manage #{g.id}", callback_data=f"gw_manage_{g.id}")])
    try: await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    except Exception: await cb.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await cb.answer()

@router.callback_query(F.data.startswith("gw_parts_"))
async def gw_parts(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        parts = (await s.execute(select(Participant).where(Participant.giveaway_id == gw_id)
                                  .order_by(Participant.id.desc()).limit(30))).scalars().all()
        if not parts: return await cb.answer("No participants.", show_alert=True)
        uids = [p.user_id for p in parts]
        users = {}
        for u in (await s.execute(select(User).where(User.telegram_id.in_(uids)))).scalars().all():
            users[u.telegram_id] = u
    text = f"{ce('star')} <b>Participants ({len(parts)})</b>\n\n"
    buttons = []
    for p in parts:
        u = users.get(p.user_id)
        name = html.escape(u.first_name or str(p.user_id)) if u else str(p.user_id)
        uname = f"@{html.escape(u.username)}" if (u and u.username) else ""
        text += f"• {name} {uname} — <b>{p.referral_count}</b> refs\n"
        buttons.append([InlineKeyboardButton(text=f"❌ Remove {name}", callback_data=f"gw_remp_{p.id}")])
    buttons.append([InlineKeyboardButton(text="↩️ Back", callback_data=f"gw_manage_{gw_id}")])
    await cb.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await cb.answer()

@router.callback_query(F.data.startswith("gw_remp_"))
async def gw_remp(cb: CallbackQuery):
    pid = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        p = (await s.execute(select(Participant).where(Participant.id == pid))).scalar_one_or_none()
        if not p: return await cb.answer("Not found.", show_alert=True)
        await s.execute(delete(Participant).where(Participant.id == pid)); await s.commit()
    await cb.answer("✅ Removed", show_alert=True)
    try: await cb.message.delete()
    except Exception: pass

@router.callback_query(F.data.startswith("gw_random_"))
async def gw_random(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found.", show_alert=True)
        if not gw.is_active: return await cb.answer("Already ended.", show_alert=True)
        parts = (await s.execute(select(Participant).where(Participant.giveaway_id == gw_id))).scalars().all()
        eligible = []
        for p in parts:
            refs = (await s.execute(select(func.count(Referral.id)).where(
                Referral.giveaway_id == gw_id, Referral.referrer_id == p.user_id))).scalar() or 0
            if refs >= gw.required_referrals: eligible.append(p)
        if not eligible: return await cb.answer("No eligible participants.", show_alert=True)
        w = random.choice(eligible)
        s.add(Winner(giveaway_id=gw_id, user_id=w.user_id, is_random=True))
        gw.is_active = False; gw.ended_at = datetime.utcnow(); await s.commit()
        wuid = w.user_id; gtitle = gw.title; gprize = gw.prize; gchat = gw.group_chat_id
    await cb.answer("✅ Winner selected!", show_alert=True)
    await cb.message.answer(f"{ce('crown')} <b>Random Winner</b>\n\n#{gw_id} · {html.escape(gtitle or '')}\nWinner ID: <code>{wuid}</code>")
    try: await cb.bot.send_message(wuid, f"{ce('crown')} <b>Congratulations!</b>\n\nYou won <b>{html.escape(gtitle or '')}</b>!\nPrize: <b>{html.escape(gprize or '')}</b>")
    except Exception: pass
    try: await cb.bot.send_message(gchat, f"{ce('crown')} <b>Winner Selected!</b>\nThe lucky user has been notified.")
    except Exception: pass

@router.callback_query(F.data.startswith("gw_end_"))
async def gw_end(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found.", show_alert=True)
        gw.is_active = False; gw.ended_at = datetime.utcnow(); await s.commit()
    await cb.answer("Ended.", show_alert=True)
    try: await cb.message.edit_text(f"🔴 Giveaway #{gw_id} ended.")
    except Exception: pass

@router.message(Command("setwin"))
async def cmd_setwin(message: Message, command: CommandObject = None):
    if message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Owner only.")
    if message.chat.type != "private":
        try: await message.delete()
        except Exception: pass
        return
    args = ((command.args if command else "") or "").strip().split()
    if not args: return await message.answer(f"{ce('star')} <code>/setwin @username</code>")
    username = args[0].lstrip("@")
    if not username: return await message.answer(f"{ce('check')} Invalid.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.is_active == True)
                              .order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No active giveaway.")
        gw.winner_username = username; await s.commit()
        gw_id = gw.id; gw_title = gw.title
    await message.answer(f"{ce('check')} Winner set\n#{gw_id} · {html.escape(gw_title or '')}\n🏆 <b>@{html.escape(username)}</b>")

@router.message(Command("rwin"))
async def cmd_rwin(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return await message.answer(f"{ce('star')} Use /rwin in group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(
            Giveaway.group_chat_id == message.chat.id, Giveaway.winner_username != None,
        ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No winner set.")
        if await mark_expired_if_needed(gw): return await message.answer(f"{ce('black_heart3')} Giveaway expired!")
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
async def cmd_setmm(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return await message.answer(f"{ce('star')} Use /setmm in group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    args = ((command.args if command else "") or "").strip().split()
    if not args: return await message.answer(f"{ce('star')} <code>/setmm &lt;number&gt;</code>")
    try: new_count = int(args[0])
    except ValueError: return await message.answer(f"{ce('check')} Number required.")
    if new_count < 0: return await message.answer(f"{ce('check')} Must be ≥ 0.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(
            Giveaway.group_chat_id == message.chat.id, Giveaway.is_active == True,
        ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw: return await message.answer(f"{ce('check')} No active giveaway.")
        old = gw.required_referrals; gw.required_referrals = new_count; await s.commit()
        gw_id = gw.id
    await message.answer(f"{ce('check')} Min: {old} → {new_count}\n{ce('sparkle')} #{gw_id}")

# ═════════════════════════════════════════════════════════════════════════
# /promote /demote /stag /admins
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("promote", "promotion"))
async def cmd_promote(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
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
async def cmd_demote(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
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
async def cmd_stag(message: Message, command: CommandObject = None):
    if message.chat.type not in ("group", "supergroup"): return
    if not await is_admin(message) and message.from_user.id != OWNER_ID: return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message: return await message.answer(f"{ce('check')} Reply + /stag &lt;text&gt;")
    text = ((command.args if command else "") or "").strip()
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

# ═════════════════════════════════════════════════════════════════════════
# WELCOME EVENTS
# ═════════════════════════════════════════════════════════════════════════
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

# ═════════════════════════════════════════════════════════════════════════
# MODERATION COMMANDS (FIXED with @wraps)
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("ban"))
@_guard
@_need_reply
async def cmd_ban(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    r = (command.args if command else None) or None
    try:
        await message.bot.ban_chat_member(message.chat.id, t.id)
    except Exception as e:
        return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    async with SessionLocal() as s:
        s.add(ModLog(group_chat_id=message.chat.id, admin_id=message.from_user.id,
                     target_id=t.id, action="ban", reason=r)); await s.commit()
    await message.answer(f"{ce('check')} <b>Banned</b>\n{ce('star')} {t.mention_html()}\n{ce('crown')} By {message.from_user.mention_html()}\n{ce('heart')} {r or '—'}")

@router.message(Command("unban"))
@_guard
async def cmd_unban(message: Message, command: CommandObject = None):
    args = ((command.args if command else "") or "").split()
    if not args and not message.reply_to_message: return await message.reply("Usage: /unban <id>")
    uid = int(args[0]) if args else message.reply_to_message.from_user.id
    try: await message.bot.unban_chat_member(message.chat.id, uid)
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Unbanned.")

@router.message(Command("kick"))
@_guard
@_need_reply
async def cmd_kick(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    try:
        await message.bot.ban_chat_member(message.chat.id, t.id)
        await message.bot.unban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Kicked {t.mention_html()}")

@router.message(Command("dban"))
@_guard
@_need_reply
async def cmd_dban(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    try: await message.reply_to_message.delete()
    except Exception: pass
    try: await message.bot.ban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Deleted + banned.")

@router.message(Command("mute"))
@_guard
@_need_reply
async def cmd_mute(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    args = ((command.args if command else "") or "").split()
    dur = parse_duration(args[0]) if args else 86400
    if not dur: dur = 86400
    until = datetime.utcnow() + timedelta(seconds=dur)
    try:
        await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_muted(), until_date=until)
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Muted {t.mention_html()} for {dur}s")

@router.message(Command("unmute"))
@_guard
@_need_reply
async def cmd_unmute(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    try: await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_full())
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Unmuted {t.mention_html()}")

@router.message(Command("warn"))
@_guard
@_need_reply
async def cmd_warn(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    r = command.args if command else None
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
async def cmd_warnings(message: Message, command: CommandObject = None):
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
async def cmd_resetwarns(message: Message, command: CommandObject = None):
    t = message.reply_to_message.from_user
    async with SessionLocal() as s:
        await s.execute(delete(Warning).where(Warning.group_chat_id == message.chat.id, Warning.user_id == t.id)); await s.commit()
    await message.answer(f"{ce('check')} Warnings reset.")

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
    await message.answer(f"{ce('check')} Limit {limit}, action {action}.")

@router.message(Command("pin"))
@_guard
@_need_reply
async def cmd_pin(message: Message, command: CommandObject = None):
    try: await message.bot.pin_chat_message(message.chat.id, message.reply_to_message.message_id)
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Pinned.")

@router.message(Command("unpin"))
@_guard
@_need_reply
async def cmd_unpin(message: Message, command: CommandObject = None):
    try: await message.bot.unpin_chat_message(message.chat.id, message.reply_to_message.message_id)
    except Exception as e: return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(f"{ce('check')} Unpinned.")

@router.message(Command("del"))
@_guard
@_need_reply
async def cmd_del(message: Message, command: CommandObject = None):
    try:
        await message.reply_to_message.delete(); await message.delete()
    except Exception as e: await message.answer(f"❌ Failed: {e}")

# ═════════════════════════════════════════════════════════════════════════
# /myref
# ═════════════════════════════════════════════════════════════════════════
@router.message(Command("myref"))
async def my_ref_list(message: Message):
    if message.chat.type != "private": return await message.answer(f"{ce('star')} Use /myref in PM.")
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

# ═════════════════════════════════════════════════════════════════════════
# PARTICIPATE
# ═════════════════════════════════════════════════════════════════════════
@router.callback_query(F.data.startswith("gw_enter_"))
async def gw_enter(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    uid = cb.from_user.id
    me = await cb.bot.get_me()
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active: return await cb.answer("Giveaway ended.", show_alert=True)
        if await mark_expired_if_needed(gw): return await cb.answer("⏰ Expired!", show_alert=True)
        existing = (await s.execute(select(Participant).where(
            Participant.giveaway_id == gw_id, Participant.user_id == uid))).scalar_one_or_none()
        if existing: return await cb.answer("✅ Already entered!", show_alert=True)

        joined, checked = await check_required_channels(cb.bot, uid)
        if checked and not joined:
            await cb.answer("❌ Join @shiikasta first!", show_alert=True)
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="📢 Join @shiikasta", url="https://t.me/shiikasta")],
                    [InlineKeyboardButton(text="✅ Verify", callback_data=f"gw_verify_{gw_id}")],
                ])
                await cb.bot.send_message(uid,
                    f"{ce('check')} <b>Join @shiikasta first!</b>\n\n"
                    f"{ce('star')} After joining, tap Verify, then Participate again.",
                    reply_markup=kb)
            except Exception: pass
            return

        fj = (await s.execute(select(GroupForceJoin).where(
            GroupForceJoin.group_chat_id == gw.group_chat_id))).scalars().all()
        for r in fj:
            is_member, checked_ok = await user_in_channel(cb.bot, r.channel_chat_id, uid)
            if checked_ok and not is_member:
                return await cb.answer("❌ Join required channels first!", show_alert=True)

        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == uid))).scalar() or 0
        if refs < gw.required_referrals:
            await cb.answer(f"❌ Incomplete referrals!\nStart @{me.username} in PM", show_alert=True)
            try:
                await cb.bot.send_message(uid,
                    f"{ce('star_eyes')} <b>Referrals incomplete!</b>\n\n"
                    f"{ce('sparkle')} Need: <b>{gw.required_referrals}</b>\n"
                    f"{ce('check2')} Have: <b>{refs}</b>\n\n"
                    f"{ce('heart')} Open <b>@{me.username}</b> in PM and use /myref!")
            except Exception: pass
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
        except Exception: pass
    await cb.answer("🎉 You're in!", show_alert=True)

@router.callback_query(F.data.startswith("gw_verify_"))
async def gw_verify(cb: CallbackQuery):
    joined, checked = await check_required_channels(cb.bot, cb.from_user.id)
    if checked and not joined:
        return await cb.answer("❌ Still not joined. Join @shiikasta!", show_alert=True)
    await cb.answer("✅ Verified! Tap Participate again.", show_alert=True)
    try: await cb.message.delete()
    except Exception: pass

# ═════════════════════════════════════════════════════════════════════════
# @ADMIN MENTION HANDLER
# ═════════════════════════════════════════════════════════════════════════
@router.message(F.chat.type.in_({"group", "supergroup"}))
async def on_admin_mention(message: Message):
    if not message.text: return
    if message.text.startswith("/"): return
    if "@admin" not in message.text.lower(): return
    try:
        await message.reply(f"{ce('check')} <b>Sent to admins!</b>\n\n{ce('heart')} An admin will respond.")
    except Exception: pass
    try:
        admins = await message.bot.get_chat_administrators(message.chat.id)
        for a in admins:
            if a.user.id == message.bot.id or a.user.is_bot: continue
            try:
                await message.bot.send_message(a.user.id,
                    f"{ce('star')} <b>@admin mention</b> in {html.escape(message.chat.title or 'group')}\n\n"
                    f"{ce('crown')} From: {message.from_user.mention_html()}\n"
                    f"{ce('heart')} {html.escape(message.text[:200])}")
            except Exception: pass
    except Exception: pass

# ═════════════════════════════════════════════════════════════════════════
# MESSAGE COUNTER (LAST)
# ═════════════════════════════════════════════════════════════════════════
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

# ═════════════════════════════════════════════════════════════════════════
async def main():
    print("═" * 60, flush=True)
    print("🚀 Starting Premium Bot v5", flush=True)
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
