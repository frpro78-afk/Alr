"""
Premium Telegram Bot — Single Group Edition
============================================
Env:
    BOT_TOKEN     required (unless bot set via website admin)
    OWNER_ID      default 9281506951
    DATABASE_URL  default sqlite+aiosqlite:///./bot.db
    ADMIN_KEY     default "owner123" (protects /admin on website)
    PORT          Render sets this automatically
"""
import asyncio, html, os, random, re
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
    CallbackQuery, ChatMemberUpdated, ChatPermissions,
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
    "heart":"5222133680167741035","bow":"5222006059509509203",
    "bow2":"5224447838611598741","ring":"5222180327807548382",
    "bow3":"5222228787923546489","cute":"5221954751830191413",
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
FALLBACKS = {
    "heart":"❤️","bow":"🎀","ring":"💍","cute":"🥰","star_eyes":"🤩",
    "white_heart":"🤍","moon":"🌙","crown":"👑","check":"✅",
    "black_heart":"🖤","cherry":"🍒","rose":"🌹","kiss":"😘",
    "strawberry":"🍓","star":"⭐","butterfly":"🦋","flower":"🌸",
    "sparkle":"🌟","check2":"✅","lipstick":"💄","star3":"🌟",
    "pill":"💊","star4":"🌟","star5":"🌟","full_moon":"🌕",
    "black_heart3":"🖤","cat":"🐱","black_heart4":"🖤",
}

def ce(name: str, fallback: str | None = None) -> str:
    eid = CUSTOM_EMOJIS.get(name)
    fb = fallback or FALLBACKS.get(name, "✨")
    return f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb

def fancy(text: str) -> str:
    out = []
    for c in text:
        code = ord(c)
        if 'a' <= c <= 'z': out.append(chr(0x1D5EE + code - ord('a')))
        elif 'A' <= c <= 'Z': out.append(chr(0x1D5D4 + code - ord('A')))
        elif '0' <= c <= '9': out.append(chr(0x1D7EC + code - ord('0')))
        else: out.append(c)
    return ''.join(out)

def make_participate_button(gw_id: int) -> InlineKeyboardButton:
    try:
        return InlineKeyboardButton(
            text="Participate", callback_data=f"gw_enter_{gw_id}",
            icon_custom_emoji_id="5222277290989218550",
        )
    except Exception:
        return InlineKeyboardButton(
            text="🎁 Participate", callback_data=f"gw_enter_{gw_id}",
        )

def make_welcome_button(bot_username: str, btn_text: str) -> InlineKeyboardButton:
    url = f"https://t.me/{bot_username}?start=active_gw"
    try:
        return InlineKeyboardButton(
            text=btn_text or "Check Active Giveaway",
            url=url,
            icon_custom_emoji_id="5222277290989218550",
        )
    except Exception:
        return InlineKeyboardButton(
            text=f"🎁 {btn_text or 'Check Active Giveaway'}",
            url=url,
        )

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
        ):
            try: await conn.execute(sql_text(ddl))
            except Exception: pass

# ═════════════════════════════════════════════════════════════════════════
async def get_setting(key: str, default=None):
    async with SessionLocal() as s:
        row = (await s.execute(select(Settings).where(Settings.key == key))).scalar_one_or_none()
        return row.value if row else default

async def set_setting(key: str, value):
    async with SessionLocal() as s:
        row = (await s.execute(select(Settings).where(Settings.key == key))).scalar_one_or_none()
        if row: row.value = value
        else: s.add(Settings(key=key, value=value))
        await s.commit()

async def get_active_bot_token() -> str:
    """Return active bot token from DB or env."""
    async with SessionLocal() as s:
        cfg = (await s.execute(
            select(BotConfig).where(BotConfig.is_active == True).limit(1)
        )).scalar_one_or_none()
        if cfg and cfg.bot_token:
            return cfg.bot_token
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

def parse_duration(text: str) -> int:
    if not text: return 0
    m = DURATION_RE.match(text.strip().lower())
    if not m: return 0
    return int(m.group(1)) * {"s":1,"m":60,"h":3600,"d":86400}[m.group(2)]

async def is_admin(message: Message, user_id=None) -> bool:
    uid = user_id or message.from_user.id
    try:
        m = await message.bot.get_chat_member(message.chat.id, uid)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception: return False

async def bot_is_admin(message: Message) -> bool:
    me = await message.bot.get_me()
    try:
        m = await message.bot.get_chat_member(message.chat.id, me.id)
        return m.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception: return False

DEFAULT_WELCOME = (
    f"{ce('crown')} <b>Welcome to {{chat_name}}</b> {ce('crown')}\n\n"
    f"{ce('star_eyes')} {{mention}} just joined us! {ce('star_eyes')}\n\n"
    f"{ce('ring')} <b>Name:</b> {{first_name}}\n"
    f"{ce('heart')} <b>Username:</b> {{username}}\n"
    f"{ce('sparkle')} <b>Member #</b>{{member_count}}\n\n"
    f"{ce('flower')} We're so happy to have you here!\n\n"
    f"{ce('crown')} <b>Enjoy your stay!</b> {ce('crown')}"
)
DEFAULT_LEAVE = (
    f"{ce('white_heart')} <b>{{first_name}}</b> left the group.\n"
    f"{ce('rose')} We'll miss you — members: {{member_count}}"
)
DEFAULT_WELCOME_BTN = "Check Active Giveaway"

# ═════════════════════════════════════════════════════════════════════════
router = Router()

class GiveawayFlow(StatesGroup):
    waiting_title = State()
    waiting_description = State()
    waiting_prize = State()
    waiting_host = State()
    waiting_rules = State()

async def _intercept_cancel(message: Message, state: FSMContext) -> bool:
    if not (message.text and message.text.startswith("/")): return False
    if (message.text or "").strip().lower().startswith("/cancel"):
        await state.clear()
        await message.answer(f"{ce('check')} Cancelled.")
        return True
    await message.answer(
        f"{ce('star')} You're in the middle of a flow.\n"
        f"Send your response, or /cancel to abort."
    )
    return True

async def send_welcome(bot, chat, grp, user, count):
    tpl = grp.welcome_text or DEFAULT_WELCOME
    text = render_template(tpl, member=user, chat=chat, count=count)
    me = await bot.get_me()
    btn_text = grp.welcome_button_text or DEFAULT_WELCOME_BTN
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [make_welcome_button(me.username, btn_text)]
    ])
    try:
        await bot.send_message(chat.id, text, reply_markup=kb)
    except Exception:
        pass

# ─── /start ────────────────────────────────────────────────────────────────
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    args = command.args or ""
    me = await message.bot.get_me()

    # ── /start active_gw — show active giveaway (from welcome button) ────
    if args == "active_gw":
        async with SessionLocal() as s:
            gw = (await s.execute(
                select(Giveaway).where(Giveaway.is_active == True)
                .order_by(Giveaway.id.desc()).limit(1)
            )).scalar_one_or_none()
            if not gw:
                return await message.answer(
                    f"{ce('star')} <b>No active giveaway right now</b>\n\n"
                    f"{ce('flower')} Stay tuned for the next one!"
                )
            kb = InlineKeyboardMarkup(inline_keyboard=[[make_participate_button(gw.id)]])
            text = (
                f"{ce('crown')} <b>{html.escape(gw.title or '')}</b> {ce('crown')}\n\n"
                f"{html.escape(gw.description or '')}\n\n"
                f"{ce('ring')} <b>Prize:</b> {html.escape(gw.prize or '')}\n"
                f"{ce('star')} <b>Host:</b> {html.escape(gw.host_username or '')}\n"
                f"{ce('sparkle')} <b>Min referrals:</b> {gw.required_referrals}\n\n"
                f"{ce('flower')} <b>Rules:</b>\n{html.escape(gw.rules or '')}\n\n"
                f"{ce('star_eyes')} Press <b>Participate</b> below to enter!"
            )
            return await message.answer(text, reply_markup=kb)

    # ── /start showref — show all referral links ──────────────────────────
    if args == "showref":
        async with SessionLocal() as s:
            giveaways = (await s.execute(
                select(Giveaway).where(Giveaway.is_active == True)
                .order_by(Giveaway.id.desc()).limit(10)
            )).scalars().all()
            if not giveaways:
                return await message.answer(f"{ce('star')} No active giveaways right now.")
            text = f"{ce('star')} <b>Your Referral Links</b>\n\n"
            for g in giveaways:
                refs = (await s.execute(select(func.count(Referral.id)).where(
                    Referral.giveaway_id == g.id,
                    Referral.referrer_id == message.from_user.id,
                ))).scalar() or 0
                link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
                text += (f"{ce('crown')} <b>#{g.id} {html.escape(g.title or '')}</b>\n"
                         f"  {ce('ring')} {html.escape(g.prize or '')}\n"
                         f"  {ce('sparkle')} Referrals: <b>{refs}</b> / {g.required_referrals}\n"
                         f"  <code>{link}</code>\n\n")
            text += f"{ce('cat')} Share your link to invite friends!"
            return await message.answer(text)

    ref_result = None
    async with SessionLocal() as s:
        existing = (await s.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )).scalar_one_or_none()
        is_new = existing is None
        if is_new:
            s.add(User(telegram_id=message.from_user.id,
                       username=message.from_user.username,
                       first_name=message.from_user.first_name))
        else:
            existing.username = message.from_user.username
            existing.first_name = message.from_user.first_name

        if args.startswith("ref_") and is_new:
            parts = args.split("_")
            if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                rid, gid = int(parts[1]), int(parts[2])
                if rid != message.from_user.id:
                    gw = (await s.execute(
                        select(Giveaway).where(Giveaway.id == gid, Giveaway.is_active == True)
                    )).scalar_one_or_none()
                    if gw:
                        dup = (await s.execute(
                            select(Referral).where(
                                Referral.giveaway_id == gid,
                                Referral.referred_id == message.from_user.id,
                            )
                        )).scalar_one_or_none()
                        if not dup:
                            s.add(Referral(giveaway_id=gid, referrer_id=rid,
                                           referred_id=message.from_user.id, verified=True))
                            ref_result = (rid, gid, gw.title, gw.required_referrals)
        await s.commit()

    text = (f"{ce('crown')} <b>Welcome to Premium Bot</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} Giveaways · Group Management · Moderation\n")
    if ref_result:
        rid, gid, title, req = ref_result
        text += (f"\n{ce('flower')} You joined via referral for "
                 f"<b>{html.escape(title)}</b> (#{gid}).\n"
                 f"{ce('star')} To participate you need <b>{req} referrals</b>.\n"
                 f"{ce('cat')} Use /myref to see your links.")
    if message.from_user.id == OWNER_ID:
        text += f"\n\n{ce('ring')} <b>Owner:</b> /panel"
    await message.answer(text)

# ─── /help ────────────────────────────────────────────────────────────────
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(
            f"{ce('crown')} <b>Group Commands</b> {ce('crown')}\n\n"
            f"{ce('sparkle')} <b>Giveaway</b>\n"
            f"/ngst — start new giveaway (5-step flow)\n"
            f"/glist — list giveaways\n"
            f"/setmm &lt;n&gt; — set min referrals (admin)\n"
            f"/rwin — announce winner (any admin)\n\n"
            f"{ce('star')} <b>Group management</b>\n"
            f"/promote — reply to promote admin\n"
            f"/demote — reply to demote\n"
            f"/stag &lt;text&gt; — reply to tag a member\n"
            f"/admins — list admins\n\n"
            f"{ce('heart')} <b>Moderation</b>\n"
            f"/ban /unban /kick /dban /mute /unmute\n"
            f"/warn /warnings /resetwarns /warnlimit\n"
            f"/pin /unpin /del"
        )
    else:
        await message.answer(
            f"{ce('star')} <b>Commands</b>\n\n"
            f"{ce('heart')} /myref — your referral links\n"
            f"{ce('sparkle')} /help — this message"
        )

# ─── /panel (owner) ────────────────────────────────────────────────────────
@router.message(Command("panel"))
async def cmd_panel(message: Message):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    async with SessionLocal() as s:
        u = (await s.execute(select(func.count(User.id)))).scalar() or 0
        g = (await s.execute(select(func.count(Group.id)))).scalar() or 0
        gw = (await s.execute(select(func.count(Giveaway.id)).where(Giveaway.is_active == True))).scalar() or 0
        p = (await s.execute(select(func.count(Participant.id)))).scalar() or 0
    await message.answer(
        f"{ce('crown')} <b>Owner Panel</b> {ce('crown')}\n\n"
        f"{ce('sparkle')} Users: <b>{u}</b> · Groups: <b>{g}</b>\n"
        f"{ce('star')} Active giveaways: <b>{gw}</b> · Participants: <b>{p}</b>\n\n"
        f"{ce('heart')} <b>Commands (in DM)</b>\n"
        f"/setwin @username — set winner for active giveaway\n\n"
        f"{ce('crown')} <b>Website admin</b>\n"
        f"Open <code>/admin?key=YOUR_KEY</code> on the website\n"
        f"• Edit welcome message\n"
        f"• Add/switch bot token\n"
        f"• Manage giveaway settings"
    )

# ─── /ngst — 5-step giveaway flow (posts to GROUP) ─────────────────────────
@router.message(Command("ngst"))
async def cmd_ngst(message: Message, state: FSMContext):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /ngst in the group.")
    if not await is_admin(message):
        return await message.answer(f"{ce('check')} Group admins only.")
    await state.clear()
    await state.update_data(group_chat_id=message.chat.id,
                            admin_id=message.from_user.id)
    await state.set_state(GiveawayFlow.waiting_title)
    await message.answer(
        f"{ce('star')} <b>New Giveaway · Step 1/5 — Title</b>\n\n"
        f"{ce('sparkle')} Send the <b>title</b>.\n"
        f"Example: <i>iPhone 15 Mega Giveaway</i>\n\n"
        f"Type /cancel to abort."
    )

@router.message(GiveawayFlow.waiting_title)
async def gw_title(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    title = (message.text or message.caption or "").strip()[:120]
    if not title:
        return await message.answer(f"{ce('check')} Title can't be empty.")
    await state.update_data(title=title)
    await state.set_state(GiveawayFlow.waiting_description)
    await message.answer(
        f"{ce('star')} <b>Step 2/5 — Description</b>\n\n"
        f"{ce('flower')} Send a short <b>description</b>.\n\n"
        f"Type /cancel to abort."
    )

@router.message(GiveawayFlow.waiting_description)
async def gw_description(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    desc = (message.text or message.caption or "").strip()[:1000]
    if not desc:
        return await message.answer(f"{ce('check')} Description can't be empty.")
    await state.update_data(description=desc)
    await state.set_state(GiveawayFlow.waiting_prize)
    await message.answer(
        f"{ce('ring')} <b>Step 3/5 — Prize</b>\n\n"
        f"{ce('crown')} How much is the prize worth?\n"
        f"Example: <i>₹100 Redeem Code</i>\n\n"
        f"Type /cancel to abort."
    )

@router.message(GiveawayFlow.waiting_prize)
async def gw_prize(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    prize = (message.text or message.caption or "").strip()[:256]
    if not prize:
        return await message.answer(f"{ce('check')} Prize can't be empty.")
    await state.update_data(prize=prize)
    await state.set_state(GiveawayFlow.waiting_host)
    await message.answer(
        f"{ce('crown')} <b>Step 4/5 — Hosted by</b>\n\n"
        f"{ce('star')} Who's hosting this giveaway? Send their <b>username</b>.\n"
        f"Example: <i>@yourusername</i>\n\n"
        f"Type /cancel to abort."
    )

@router.message(GiveawayFlow.waiting_host)
async def gw_host(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    host = (message.text or message.caption or "").strip()[:128]
    if not host:
        return await message.answer(f"{ce('check')} Host username required.")
    if not host.startswith("@"): host = "@" + host
    await state.update_data(host=host)
    await state.set_state(GiveawayFlow.waiting_rules)
    await message.answer(
        f"{ce('star')} <b>Step 5/5 — Rules</b>\n\n"
        f"{ce('sparkle')} Send the <b>rules</b> of this giveaway.\n\n"
        f"Type /cancel to abort."
    )

@router.message(GiveawayFlow.waiting_rules)
async def gw_rules(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if await _intercept_cancel(message, state): return
    rules = (message.text or message.caption or "").strip()[:1000] or "No specific rules."
    await state.clear()

    async with SessionLocal() as s:
        # AUTO-END previous active giveaways for this group (only 1 active at a time)
        await s.execute(sql_text(
            "UPDATE giveaways SET is_active = 0 WHERE group_chat_id = :gid AND is_active = 1"
        ), {"gid": data["group_chat_id"]})
        gw = Giveaway(
            group_chat_id=data["group_chat_id"],
            title=data["title"],
            description=data["description"],
            prize=data["prize"],
            host_username=data["host"],
            rules=rules,
            required_referrals=3,
            is_active=True,
        )
        s.add(gw)
        await s.commit()
        gw_id = gw.id
        group_chat_id = data["group_chat_id"]

    kb = InlineKeyboardMarkup(inline_keyboard=[[make_participate_button(gw_id)]])
    channel_text = (
        f"{ce('crown')} <b>{html.escape(data['title'])}</b> {ce('crown')}\n\n"
        f"{html.escape(data['description'])}\n\n"
        f"{ce('ring')} <b>Prize:</b> {html.escape(data['prize'])}\n"
        f"{ce('star')} <b>Hosted by:</b> {html.escape(data['host'])}\n"
        f"{ce('sparkle')} <b>Min referrals:</b> 3\n\n"
        f"{ce('flower')} <b>Rules:</b>\n{html.escape(rules)}\n\n"
        f"{ce('star_eyes')} Press <b>Participate</b> below to enter!"
    )
    try:
        await message.bot.send_message(group_chat_id, channel_text, reply_markup=kb)
    except Exception as e:
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one()
            gw.is_active = False
            await s.commit()
        return await message.answer(
            f"{ce('check')} Could not post giveaway: <code>{html.escape(str(e))}</code>"
        )

    await message.answer(
        f"{ce('check')} Giveaway <b>#{gw_id}</b> posted!\n\n"
        f"{ce('star')} <b>Title:</b> {html.escape(data['title'])}\n"
        f"{ce('ring')} <b>Prize:</b> {html.escape(data['prize'])}\n"
        f"{ce('crown')} <b>Host:</b> {html.escape(data['host'])}\n\n"
        f"{ce('star')} Change min referrals: <code>/setmm &lt;n&gt;</code>\n"
        f"{ce('heart')} Owner sets winner via <code>/setwin @user</code> in DM"
    )

# ─── /glist ────────────────────────────────────────────────────────────────
@router.message(Command("glist"))
async def cmd_glist(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /glist in the group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    async with SessionLocal() as s:
        gws = (await s.execute(
            select(Giveaway).where(Giveaway.group_chat_id == message.chat.id)
            .order_by(Giveaway.id.desc()).limit(10)
        )).scalars().all()
    if not gws:
        return await message.answer(f"{ce('star')} No giveaways yet. Use /ngst.")
    text = f"{ce('crown')} <b>Giveaways</b> {ce('crown')}\n\n"
    for g in gws:
        status = f"{ce('check2')} Active" if g.is_active else f"{ce('black_heart3')} Ended"
        text += (
            f"{ce('sparkle')} <b>#{g.id}</b> · {html.escape(g.title or '')}\n"
            f"  {status} · {g.required_referrals} refs · {ce('ring')} {html.escape(g.prize or '')}\n"
        )
        if g.winner_username:
            text += f"  {ce('crown')} Winner: @{g.winner_username}\n"
        text += "\n"
    await message.answer(text)

# ─── /setwin — OWNER ONLY from DM ──────────────────────────────────────────
@router.message(Command("setwin"))
async def cmd_setwin(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    if message.chat.type != "private":
        try: await message.delete()
        except Exception: pass
        return await message.bot.send_message(
            OWNER_ID,
            f"{ce('star')} <b>Use /setwin in the bot's DM.</b>\n"
            f"{ce('heart')} Open the bot privately and send <code>/setwin @username</code>"
        )

    args = (command.args or "").strip().split()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Winner</b>\n\n"
            f"{ce('crown')} Usage: <code>/setwin @username</code>\n\n"
            f"{ce('heart')} Sets the winner for the <b>currently active</b> giveaway.\n"
            f"{ce('sparkle')} Group admins can then run <code>/rwin</code> in the group to announce."
        )

    username = args[0].lstrip("@")
    if not username:
        return await message.answer(f"{ce('check')} Invalid username.")

    async with SessionLocal() as s:
        gw = (await s.execute(
            select(Giveaway).where(Giveaway.is_active == True)
            .order_by(Giveaway.id.desc()).limit(1)
        )).scalar_one_or_none()
        if not gw:
            return await message.answer(
                f"{ce('check')} No active giveaway found.\n"
                f"{ce('star')} Group admin must start one with /ngst first."
            )
        gw.winner_username = username
        await s.commit()
        gw_id = gw.id
        gw_title = gw.title
        gw_prize = gw.prize

    await message.answer(
        f"{ce('check')} <b>Winner set</b> {ce('check')}\n\n"
        f"{ce('sparkle')} Giveaway: <b>#{gw_id}</b> · {html.escape(gw_title or '')}\n"
        f"{ce('ring')} Prize: {html.escape(gw_prize or '')}\n"
        f"{ce('crown')} Winner: <b>@{html.escape(username)}</b>\n\n"
        f"{ce('heart')} Any group admin can now run <b>/rwin</b> in the group."
    )

# ─── /rwin — group admin or owner ──────────────────────────────────────────
@router.message(Command("rwin"))
async def cmd_rwin(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /rwin in the group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")

    async with SessionLocal() as s:
        gw = (await s.execute(
            select(Giveaway).where(
                Giveaway.group_chat_id == message.chat.id,
                Giveaway.winner_username != None,
            ).order_by(Giveaway.id.desc()).limit(1)
        )).scalar_one_or_none()
        if not gw:
            return await message.answer(
                f"{ce('check')} No winner set.\n"
                f"{ce('heart')} The owner must set one via <code>/setwin @user</code> in DM."
            )
        username = gw.winner_username
        title = gw.title or "Giveaway"
        prize = gw.prize or "Reward"
        host = gw.host_username or "@admin"
        gw_id = gw.id

    announcer = message.from_user.mention_html()
    fancy_win = fancy("WINNER WINNER")
    text = (
        f"{ce('star_eyes')} <b>{fancy_win}</b> {ce('star_eyes')}\n\n"
        f"{ce('crown')} <b>Congratulations</b> @{html.escape(username)}!\n\n"
        f"{ce('sparkle')} <b>Giveaway:</b> {html.escape(title)}\n"
        f"{ce('ring')} <b>Prize:</b> {html.escape(prize)}\n"
        f"{ce('crown')} <b>Hosted by:</b> {html.escape(host)}\n"
        f"{ce('star')} <b>Announced by:</b> {announcer}\n\n"
        f"{ce('heart')} <b>DM {html.escape(host)} to claim your gift!</b>\n\n"
        f"{ce('check2')} Thanks to everyone who participated!"
    )
    await message.answer(text)

# ─── /setmm ────────────────────────────────────────────────────────────────
@router.message(Command("setmm"))
async def cmd_setmm(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /setmm in the group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    args = (command.args or "").strip().split()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Minimum Members</b>\n\n"
            f"{ce('heart')} <code>/setmm &lt;number&gt;</code>"
        )
    try:
        new_count = int(args[0])
    except ValueError:
        return await message.answer(f"{ce('check')} Number required.")
    if new_count < 0:
        return await message.answer(f"{ce('check')} Must be 0 or higher.")

    async with SessionLocal() as s:
        gw = (await s.execute(
            select(Giveaway).where(
                Giveaway.group_chat_id == message.chat.id,
                Giveaway.is_active == True,
            ).order_by(Giveaway.id.desc()).limit(1)
        )).scalar_one_or_none()
        if not gw:
            return await message.answer(f"{ce('check')} No active giveaway.")
        old = gw.required_referrals
        gw.required_referrals = new_count
        await s.commit()
        gw_id = gw.id

    await message.answer(
        f"{ce('check')} <b>Minimum members updated</b>\n\n"
        f"{ce('sparkle')} Giveaway: <b>#{gw_id}</b>\n"
        f"{ce('heart')} Required: <b>{old}</b> → <b>{new_count}</b>"
    )

# ─── /promote ──────────────────────────────────────────────────────────────
@router.message(Command("promote"))
async def cmd_promote(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /promote in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message:
        return await message.answer(f"{ce('check')} Reply to a member with /promote")
    target = message.reply_to_message.from_user
    if target.id in (message.bot.id, message.from_user.id):
        return await message.reply("❌ Can't promote this user.")
    try:
        await message.bot.promote_chat_member(
            chat_id=message.chat.id, user_id=target.id,
            can_manage_chat=True, can_delete_messages=True,
            can_manage_video_chats=True, can_restrict_members=True,
            can_promote_members=True, can_change_info=True,
            can_invite_users=True, can_pin_messages=True,
        )
    except Exception as e:
        return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(
        f"{ce('crown')} <b>Promoted to Admin</b> {ce('crown')}\n\n"
        f"{ce('star')} {target.mention_html()}\n"
        f"{ce('heart')} By {message.from_user.mention_html()}"
    )

@router.message(Command("demote"))
async def cmd_demote(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /demote in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message:
        return await message.answer(f"{ce('check')} Reply to an admin with /demote")
    target = message.reply_to_message.from_user
    if target.id == message.bot.id:
        return await message.reply("❌ Can't demote myself.")
    try:
        await message.bot.promote_chat_member(
            chat_id=message.chat.id, user_id=target.id,
            can_manage_chat=False, can_delete_messages=False,
            can_manage_video_chats=False, can_restrict_members=False,
            can_promote_members=False, can_change_info=False,
            can_invite_users=False, can_pin_messages=False,
        )
    except Exception as e:
        return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(
        f"{ce('check')} <b>Demoted</b>\n\n"
        f"{ce('star')} {target.mention_html()}"
    )

@router.message(Command("stag"))
async def cmd_stag(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer(f"{ce('star')} Use /stag in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message:
        return await message.answer(f"{ce('check')} Reply + <code>/stag &lt;text&gt;</code>")
    text = (command.args or "").strip()
    if not text:
        return await message.answer(f"{ce('star')} Provide text: <code>/stag &lt;text&gt;</code>")
    target = message.reply_to_message.from_user
    await message.answer(f"{text}\n\n{target.mention_html()}")

@router.message(Command("admins", "adminlist"))
async def cmd_admins(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    try: admins = await message.bot.get_chat_administrators(message.chat.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    text = f"{ce('crown')} <b>Group Admins</b> {ce('crown')}\n\n"
    for a in admins:
        role = f"{ce('crown')}" if a.status == ChatMemberStatus.CREATOR else f"{ce('star')}"
        text += f"{role} {a.user.mention_html()}\n"
    await message.reply(text)

# ─── Welcome / Leave events ────────────────────────────────────────────────
@router.my_chat_member()
async def on_bot(event: ChatMemberUpdated):
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == event.chat.id))).scalar_one_or_none()
        if not grp:
            s.add(Group(chat_id=event.chat.id, title=event.chat.title)); await s.commit()

@router.chat_member()
async def on_member(event: ChatMemberUpdated):
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == event.chat.id))).scalar_one_or_none()
        if not grp:
            grp = Group(chat_id=event.chat.id, title=event.chat.title)
            s.add(grp); await s.flush()
        old = event.old_chat_member.status
        new = event.new_chat_member.status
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
            text = render_template(tpl, member=user, chat=event.chat, count=cnt)
            try: await event.bot.send_message(event.chat.id, text)
            except Exception: pass
        await s.commit()

# ─── Moderation ────────────────────────────────────────────────────────────
def _guard(func):
    async def wrapper(message: Message, *a, **kw):
        if message.chat.type not in ("group", "supergroup"): return
        if not await is_admin(message): return await message.reply(f"{ce('check')} Admin only.")
        if not await bot_is_admin(message): return await message.reply(f"{ce('check')} I need admin rights.")
        return await func(message, *a, **kw)
    return wrapper

def _need_reply(func):
    async def wrapper(message: Message, *a, **kw):
        if not message.reply_to_message:
            return await message.reply(f"{ce('check')} Reply to a message.")
        return await func(message, *a, **kw)
    return wrapper

def _muted(): return ChatPermissions(can_send_messages=False)
def _full():
    return ChatPermissions(
        can_send_messages=True, can_send_audios=True, can_send_documents=True,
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
        s.add(ModLog(group_chat_id=message.chat.id, admin_id=message.from_user.id,
                     target_id=t.id, action="ban", reason=r)); await s.commit()
    await message.answer(
        f"{ce('check')} <b>Banned</b>\n"
        f"{ce('star')} {t.mention_html()}\n"
        f"{ce('crown')} By {message.from_user.mention_html()}\n"
        f"{ce('heart')} {r or '—'}"
    )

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
async def cmd_kick(message: Message, command: CommandObject):
    t = message.reply_to_message.from_user
    try:
        await message.bot.ban_chat_member(message.chat.id, t.id)
        await message.bot.unban_chat_member(message.chat.id, t.id)
    except Exception as e: return await message.reply(f"Fail: {e}")
    await message.answer(f"{ce('check')} Kicked {t.mention_html()}")

@router.message(Command("dban"))
@_guard
@_need_reply
async def cmd_dban(message: Message, command: CommandObject):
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
    args = (command.args or "").split()
    dur = parse_duration(args[0]) if args else 86400
    if not dur: dur = 86400
    until = datetime.utcnow() + timedelta(seconds=dur)
    try:
        await message.bot.restrict_chat_member(message.chat.id, t.id,
                                               permissions=_muted(), until_date=until)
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
        s.add(Warning(group_chat_id=message.chat.id, user_id=t.id, reason=r))
        await s.flush()
        cnt = len((await s.execute(select(Warning).where(
            Warning.group_chat_id == message.chat.id, Warning.user_id == t.id
        ))).scalars().all())
        grp = (await s.execute(select(Group).where(Group.chat_id == message.chat.id))).scalar_one_or_none()
        limit = grp.warn_limit if grp else 3
        action = grp.warn_action if grp else "kick"
        await s.commit()
    await message.answer(f"{ce('star')} Warning {cnt}/{limit} for {t.mention_html()}")
    if cnt >= limit:
        try:
            if action == "ban": await message.bot.ban_chat_member(message.chat.id, t.id)
            elif action == "kick":
                await message.bot.ban_chat_member(message.chat.id, t.id)
                await message.bot.unban_chat_member(message.chat.id, t.id)
            elif action == "mute":
                await message.bot.restrict_chat_member(message.chat.id, t.id, permissions=_muted())
            await message.answer(f"{ce('crown')} Auto-{action} executed.")
        except Exception as e: await message.answer(f"Auto-action failed: {e}")

@router.message(Command("warnings"))
async def cmd_warnings(message: Message):
    if message.chat.type not in ("group", "supergroup"): return
    t = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    async with SessionLocal() as s:
        rows = (await s.execute(select(Warning).where(
            Warning.group_chat_id == message.chat.id, Warning.user_id == t.id
        ))).scalars().all()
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
        await s.execute(delete(Warning).where(
            Warning.group_chat_id == message.chat.id, Warning.user_id == t.id)); await s.commit()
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

# ─── /myref ────────────────────────────────────────────────────────────────
@router.message(Command("myref"))
async def my_ref_list(message: Message):
    if message.chat.type != "private":
        return await message.answer(f"{ce('star')} Use /myref in PM.")
    me = await message.bot.get_me()
    async with SessionLocal() as s:
        giveaways = (await s.execute(
            select(Giveaway).where(Giveaway.is_active == True)
            .order_by(Giveaway.id.desc()).limit(10)
        )).scalars().all()
        if not giveaways:
            return await message.answer(f"{ce('star')} No active giveaways.")
        text = f"{ce('star')} <b>Your Referral Links</b>\n\n"
        for g in giveaways:
            refs = (await s.execute(select(func.count(Referral.id)).where(
                Referral.giveaway_id == g.id,
                Referral.referrer_id == message.from_user.id,
            ))).scalar() or 0
            link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
            text += (f"{ce('crown')} <b>#{g.id} {html.escape(g.title or '')}</b>\n"
                     f"  {ce('sparkle')} {refs} / {g.required_referrals}\n"
                     f"  <code>{link}</code>\n\n")
        await message.answer(text)

# ─── Participate callback ──────────────────────────────────────────────────
@router.callback_query(F.data.startswith("gw_enter_"))
async def gw_enter(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    uid = cb.from_user.id
    me = await cb.bot.get_me()
    pm_link = f"https://t.me/{me.username}?start=showref"

    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active:
            return await cb.answer("Giveaway ended.", show_alert=True)
        existing = (await s.execute(select(Participant).where(
            Participant.giveaway_id == gw_id, Participant.user_id == uid
        ))).scalar_one_or_none()
        if existing:
            return await cb.answer("✅ You're already entered!", show_alert=True)

        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == uid
        ))).scalar() or 0

        if refs < gw.required_referrals:
            # SHORT message in group context via alert
            await cb.answer(
                f"❌ Incomplete referrals!\nOpen @{me.username} in PM",
                show_alert=True,
            )
            # Try to send PM with link if user has started bot
            try:
                kb = InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(
                        text="📩 Open Bot in PM",
                        url=pm_link,
                    )
                ]])
                await cb.bot.send_message(
                    uid,
                    f"{ce('star_eyes')} <b>Your referrals are incomplete!</b>\n\n"
                    f"{ce('sparkle')} Need: <b>{gw.required_referrals}</b>\n"
                    f"{ce('check2')} Have: <b>{refs}</b>\n\n"
                    f"{ce('heart')} Tap below to see your referral link:",
                    reply_markup=kb,
                )
            except Exception:
                pass
            return

        s.add(Participant(giveaway_id=gw_id, user_id=uid, referral_count=refs))
        await s.commit()
    await cb.answer("🎉 You're in! Good luck!", show_alert=True)

# ═════════════════════════════════════════════════════════════════════════
# WEB APP
# ═════════════════════════════════════════════════════════════════════════
web = FastAPI(title="Premium Bot")

def _esc(x): return html.escape(str(x or ""))
def _fmt(d): return d.strftime("%b %d, %Y") if d else "—"

@web.get("/", response_class=HTMLResponse)
async def home():
    try:
        template = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    except Exception as e:
        return HTMLResponse(f"<h1>Template missing</h1><p>{e}</p>")

    async with SessionLocal() as s:
        total_users = (await s.execute(select(func.count(User.id)))).scalar() or 0
        total_groups = (await s.execute(select(func.count(Group.id)))).scalar() or 0
        total_parts = (await s.execute(select(func.count(Participant.id)))).scalar() or 0
        active_gw = (await s.execute(
            select(Giveaway).where(Giveaway.is_active == True)
            .order_by(Giveaway.id.desc()).limit(20)
        )).scalars().all()
        winners_raw = (await s.execute(
            select(Winner).order_by(Winner.id.desc()).limit(20)
        )).scalars().all()
        users = (await s.execute(
            select(User).order_by(User.created_at.desc()).limit(200)
        )).scalars().all()
        groups = (await s.execute(
            select(Group).order_by(Group.created_at.desc()).limit(50)
        )).scalars().all()
        ref_counts = dict((await s.execute(
            select(Referral.referrer_id, func.count(Referral.id))
            .group_by(Referral.referrer_id)
        )).all())
        part_counts = dict((await s.execute(
            select(Participant.user_id, func.count(Participant.id))
            .group_by(Participant.user_id)
        )).all())
        winner_user_ids = [w.user_id for w in winners_raw]
        winner_users = {}
        if winner_user_ids:
            for u in (await s.execute(
                select(User).where(User.telegram_id.in_(winner_user_ids))
            )).scalars().all():
                winner_users[u.telegram_id] = u
        gw_ids = [w.giveaway_id for w in winners_raw]
        gw_map = {}
        if gw_ids:
            for g in (await s.execute(
                select(Giveaway).where(Giveaway.id.in_(gw_ids))
            )).scalars().all():
                gw_map[g.id] = g

    if active_gw:
        gw_html = '<div class="grid">'
        for g in active_gw:
            gw_html += (
                f'<div class="card">'
                f'<div class="tag">#{g.id}</div>'
                f'<h3>{_esc(g.title)}</h3>'
                f'<div class="prize">💰 {_esc(g.prize or "?")}</div>'
                f'<div class="meta">👑 Host: {_esc(g.host_username or "—")}</div>'
                f'<div class="meta">🔗 <b>{g.required_referrals}</b> referrals</div>'
                f'<div class="meta">📅 {_fmt(g.created_at)}</div>'
                f'</div>'
            )
        gw_html += '</div>'
    else:
        gw_html = '<div class="empty">No active giveaways.</div>'

    if winners_raw:
        whtml = '<ul class="winners-list">'
        for w in winners_raw:
            u = winner_users.get(w.user_id)
            name = _esc(u.first_name or "User") if u else "User"
            uname = f"@{_esc(u.username)}" if (u and u.username) else ""
            g = gw_map.get(w.giveaway_id)
            gname = _esc(g.title) if g else f"Giveaway #{w.giveaway_id}"
            prize = _esc(g.prize) if g else ""
            sel = "Random" if w.is_random else "Admin"
            whtml += (
                f'<li>'
                f'<div><b>🏆 {gname}</b>{f" · 💰 {prize}" if prize else ""}</div>'
                f'<div class="muted">{name} {uname} · {sel} · {_fmt(w.selected_at)}</div>'
                f'</li>'
            )
        whtml += '</ul>'
    else:
        whtml = '<div class="empty">No winners yet.</div>'

    if users:
        uhtml = '<table><thead><tr><th>Name</th><th>Username</th><th>Referrals</th><th>Entries</th><th>Joined</th></tr></thead><tbody>'
        for u in users:
            name = _esc(u.first_name or "—")
            uname = f"@{_esc(u.username)}" if u.username else "—"
            refs = ref_counts.get(u.telegram_id, 0)
            parts = part_counts.get(u.telegram_id, 0)
            uhtml += (
                f'<tr><td><b>{name}</b></td>'
                f'<td class="uname">{uname}</td>'
                f'<td><span class="badge">{refs}</span></td>'
                f'<td><span class="badge">{parts}</span></td>'
                f'<td class="muted">{_fmt(u.created_at)}</td></tr>'
            )
        uhtml += '</tbody></table>'
    else:
        uhtml = '<div class="empty">No members yet.</div>'

    if groups:
        ghtml = '<table><thead><tr><th>Group</th><th>Welcome</th><th>Leave</th><th>Since</th></tr></thead><tbody>'
        for g in groups:
            ghtml += (
                f'<tr><td><b>{_esc(g.title or "Unknown")}</b></td>'
                f'<td>{"✅" if g.welcome_on else "❌"}</td>'
                f'<td>{"✅" if g.leave_on else "❌"}</td>'
                f'<td class="muted">{_fmt(g.created_at)}</td></tr>'
            )
        ghtml += '</tbody></table>'
    else:
        ghtml = '<div class="empty">No groups yet.</div>'

    page = (template
            .replace("__TOTAL_USERS__", str(total_users))
            .replace("__TOTAL_GROUPS__", str(total_groups))
            .replace("__ACTIVE_GIVEAWAYS__", str(len(active_gw)))
            .replace("__TOTAL_PARTICIPANTS__", str(total_parts))
            .replace("__GIVEAWAYS_HTML__", gw_html)
            .replace("__WINNERS_HTML__", whtml)
            .replace("__USERS_HTML__", uhtml)
            .replace("__GROUPS_HTML__", ghtml))
    return HTMLResponse(page)

# ─── Admin page — welcome edit + add bot ───────────────────────────────────
@web.get("/admin", response_class=HTMLResponse)
async def admin_page(key: str = "", saved: str = ""):
    if key != ADMIN_KEY:
        return HTMLResponse("""
        <html><head><title>Admin</title><style>
        body{background:#050d09;color:#fff;font-family:sans-serif;padding:40px;max-width:600px;margin:0 auto;}
        input{padding:12px;font-size:16px;background:#0f1f18;border:1px solid #1a3327;color:#fff;border-radius:8px;width:100%;box-sizing:border-box;}
        button{padding:12px 24px;background:#10b981;color:#04110b;border:0;border-radius:8px;font-weight:700;cursor:pointer;font-size:16px;margin-top:12px;}
        h1{color:#10b981;} form{display:flex;flex-direction:column;gap:12px;}
        </style></head><body>
        <h1>🔒 Admin Access</h1>
        <form method="get" action="/admin">
            <input name="key" placeholder="Admin key" required/>
            <button type="submit">Enter</button>
        </form></body></html>
        """)

    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        bots = (await s.execute(select(BotConfig).order_by(BotConfig.id.desc()))).scalars().all()
        active_bot = next((b for b in bots if b.is_active), None)

    welcome_val = (grp.welcome_text if grp else None) or DEFAULT_WELCOME
    welcome_btn_val = (grp.welcome_button_text if grp else None) or DEFAULT_WELCOME_BTN

    bots_html = ""
    if bots:
        for b in bots:
            status = "🟢 ACTIVE" if b.is_active else "⚪ inactive"
            bots_html += (
                f'<li><b>@{_esc(b.bot_username or "?")}</b> ({_esc(b.bot_name or "?")}) — '
                f'{status} <code>{b.bot_token[:15]}...</code></li>'
            )
    else:
        bots_html = "<li>No custom bots yet — using env BOT_TOKEN</li>"

    saved_msg = ""
    if saved == "1":
        saved_msg = '<div style="background:#10b981;color:#04110b;padding:12px;border-radius:8px;margin-bottom:20px;">✅ Settings saved!</div>'
    elif saved == "bot":
        saved_msg = '<div style="background:#10b981;color:#04110b;padding:12px;border-radius:8px;margin-bottom:20px;">✅ Bot added! <b>Restart the service to activate.</b></div>'

    return HTMLResponse(f"""
    <html><head><title>Admin</title><style>
    body{{background:#050d09;color:#fff;font-family:sans-serif;padding:24px;max-width:900px;margin:0 auto;}}
    input,textarea{{padding:12px;font-size:14px;background:#0f1f18;border:1px solid #1a3327;color:#fff;border-radius:8px;width:100%;box-sizing:border-box;font-family:monospace;}}
    textarea{{min-height:180px;resize:vertical;}}
    button{{padding:12px 24px;background:#10b981;color:#04110b;border:0;border-radius:8px;font-weight:700;cursor:pointer;font-size:16px;margin-top:12px;}}
    h1,h2{{color:#10b981;}}
    .section{{background:#0f1f18;border:1px solid #1a3327;border-radius:12px;padding:24px;margin-bottom:24px;}}
    label{{display:block;color:#e5c158;font-weight:600;margin:16px 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:1px;}}
    .hint{{color:#94a3b8;font-size:13px;margin:4px 0 8px;}}
    ul{{padding-left:20px;}} code{{background:#0a1a13;padding:2px 6px;border-radius:4px;color:#10b981;}}
    </style></head><body>
    <h1>⚙️ Admin Panel</h1>
    {saved_msg}

    <div class="section">
    <h2>🎉 Welcome Message</h2>
    <p class="hint">Placeholders: {{mention}} {{first_name}} {{username}} {{chat_name}} {{member_count}}</p>
    <form method="post" action="/admin/save">
    <input type="hidden" name="key" value="{key}"/>
    <label>Welcome Text (HTML)</label>
    <textarea name="welcome_text">{_esc(welcome_val)}</textarea>
    <label>Welcome Button Text</label>
    <input name="welcome_button_text" value="{_esc(welcome_btn_val)}"/>
    <div class="hint">Button opens bot PM → shows active giveaway</div>
    <button type="submit">💾 Save Welcome Settings</button>
    </form>
    </div>

    <div class="section">
    <h2>🤖 Bots</h2>
    <ul>{bots_html}</ul>
    <p class="hint">Add a new bot to switch which one is active. Restart the service after adding.</p>
    <form method="post" action="/admin/bot">
    <input type="hidden" name="key" value="{key}"/>
    <label>Bot Token (from @BotFather)</label>
    <input name="token" placeholder="123456:ABC-DEF..." required/>
    <label>Bot Name (optional)</label>
    <input name="name" placeholder="My Premium Bot"/>
    <button type="submit">➕ Add Bot (activates it)</button>
    </form>
    </div>

    <p style="text-align:center;margin-top:40px;"><a href="/" style="color:#10b981;">← Back to website</a></p>
    </body></html>
    """)

@web.post("/admin/save")
async def admin_save(key: str = Form(...), welcome_text: str = Form(""),
                     welcome_button_text: str = Form("")):
    if key != ADMIN_KEY:
        return RedirectResponse("/admin", status_code=302)
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).order_by(Group.id).limit(1))).scalar_one_or_none()
        if grp:
            grp.welcome_text = welcome_text.strip() or None
            grp.welcome_button_text = welcome_button_text.strip() or None
            await s.commit()
    return RedirectResponse(f"/admin?key={key}&saved=1", status_code=302)

@web.post("/admin/bot")
async def admin_bot(key: str = Form(...), token: str = Form(...), name: str = Form("")):
    if key != ADMIN_KEY:
        return RedirectResponse("/admin", status_code=302)
    token = token.strip()
    try:
        import aiohttp
        async with aiohttp.ClientSession() as sess:
            async with sess.get(f"https://api.telegram.org/bot{token}/getMe", timeout=aiohttp.ClientTimeout(total=10)) as r:
                data = await r.json()
                if not data.get("ok"):
                    return RedirectResponse(f"/admin?key={key}&error=invalid", status_code=302)
                info = data["result"]
    except Exception:
        return RedirectResponse(f"/admin?key={key}&error=verify", status_code=302)

    async with SessionLocal() as s:
        await s.execute(sql_text("UPDATE bot_configs SET is_active = 0"))
        s.add(BotConfig(
            bot_token=token,
            bot_username=info.get("username"),
            bot_name=name.strip() or info.get("first_name", ""),
            is_active=True,
        ))
        await s.commit()
    return RedirectResponse(f"/admin?key={key}&saved=bot", status_code=302)

@web.get("/api/stats")
async def api_stats():
    async with SessionLocal() as s:
        return {
            "users": (await s.execute(select(func.count(User.id)))).scalar() or 0,
            "groups": (await s.execute(select(func.count(Group.id)))).scalar() or 0,
            "giveaways": (await s.execute(
                select(func.count(Giveaway.id)).where(Giveaway.is_active == True)
            )).scalar() or 0,
            "participants": (await s.execute(select(func.count(Participant.id)))).scalar() or 0,
        }

@web.get("/health")
async def health():
    return {"status": "ok"}

# ═════════════════════════════════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════════════════════════════════
async def main():
    print("═" * 60, flush=True)
    print("🚀 Starting Premium Bot", flush=True)
    print(f"   PORT env  : {os.getenv('PORT', '<unset>')}", flush=True)
    print(f"   WEB_PORT  : {WEB_PORT}", flush=True)
    print(f"   OWNER_ID  : {OWNER_ID}", flush=True)
    print(f"   DB URL    : {DATABASE_URL}", flush=True)

    # ── 1. Start web server FIRST ──
    config = uvicorn.Config(
        web, host="0.0.0.0", port=WEB_PORT,
        log_level="info", access_log=False, loop="asyncio",
    )
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve(), name="uvicorn")
    for _ in range(100):
        await asyncio.sleep(0.1)
        if getattr(server, "started", False):
            print(f"✅ Web server listening on 0.0.0.0:{WEB_PORT}", flush=True)
            break

    # ── 2. Init DB ──
    try:
        await init_db()
        print("✅ Database ready", flush=True)
    except Exception as e:
        print(f"❌ DB init failed: {e}", flush=True)
        server_task.cancel()
        raise SystemExit(1)

    # ── 3. Load bot token from DB (clone support) or env ──
    bot_token = await get_active_bot_token()
    if not bot_token:
        print("❌ No BOT_TOKEN found (env or DB).", flush=True)
        server_task.cancel()
        raise SystemExit(1)

    print(f"   TOKEN     : loaded (len={len(bot_token)}, prefix={bot_token[:10]}...)", flush=True)

    bot = Bot(token=bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        me = await bot.get_me()
        print(f"✅ Bot verified: @{me.username} (id={me.id})", flush=True)
        await set_setting("bot_username", me.username or "")
        await set_setting("bot_name", me.first_name or "")
    except Exception as e:
        print(f"❌ Bot token INVALID: {e}", flush=True)
        server_task.cancel()
        raise SystemExit(1)

    dp = Dispatcher()
    dp.include_router(router)

    print("🔄 Starting bot polling...", flush=True)
    try:
        await dp.start_polling(bot)
    except Exception as e:
        print(f"❌ Polling crashed: {e}", flush=True)
        raise
    finally:
        print("🛑 Shutting down...", flush=True)
        server_task.cancel()
        try: await server_task
        except Exception: pass

if __name__ == "__main__":
    asyncio.run(main())
