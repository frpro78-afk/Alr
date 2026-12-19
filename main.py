"""
Premium Telegram Bot — Single File
==================================
pip install -r requirements.txt
BOT_TOKEN=xxxx python main.py

Env:
    BOT_TOKEN     required
    OWNER_ID      default 9281506951
    DATABASE_URL  default sqlite+aiosqlite:///./bot.db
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
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime, ForeignKey, Integer,
    String, Text, UniqueConstraint, delete, func, select,
)
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

# ═════════════════════════════════════════════════════════════════════════
# CONFIG
# ═════════════════════════════════════════════════════════════════════════
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "9281506951"))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
WEB_PORT = int(os.getenv("PORT") or os.getenv("WEB_PORT") or "8000")
TEMPLATES = Path(__file__).parent / "templates"

# ═════════════════════════════════════════════════════════════════════════
# CUSTOM EMOJIS — 52 total (40 original + 12 new)
# ═════════════════════════════════════════════════════════════════════════
CUSTOM_EMOJIS = {
    # ── Original ──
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
    # ── New 12 ──
    "flower":"5222363860350037409",
    "sparkle":"5222453522087309309",
    "check2":"5222165639019392756",
    "lipstick":"5221943340102083807",
    "star3":"5224566929464783987",
    "pill":"5222197095359869358",
    "star4":"5224363395259590390",
    "star5":"5224619950836051740",
    "full_moon":"5224713967670162763",
    "black_heart3":"5222339911612395277",
    "cat":"5222003546953642151",
    "black_heart4":"5222406054108755252",
}

FALLBACKS = {
    "heart":"❤️","bow":"🎀","ring":"💍","cute":"🥰","star_eyes":"🤩",
    "white_heart":"🤍","moon":"🌙","crown":"👑","check":"✅",
    "black_heart":"🖤","cherry":"🍒","rose":"🌹","kiss":"😘",
    "strawberry":"🍓","star":"⭐","butterfly":"🦋",
    "flower":"🌸","sparkle":"🌟","check2":"✅","lipstick":"💄",
    "star3":"🌟","pill":"💊","star4":"🌟","star5":"🌟",
    "full_moon":"🌕","black_heart3":"🖤","cat":"🐱","black_heart4":"🖤",
}

def ce(name: str, fallback: str | None = None) -> str:
    eid = CUSTOM_EMOJIS.get(name)
    fb = fallback or FALLBACKS.get(name, "✨")
    return f'<tg-emoji emoji-id="{eid}">{fb}</tg-emoji>' if eid else fb

def fancy(text: str) -> str:
    """ASCII → 𝗕𝗼𝗹𝗱 𝗦𝗮𝗻𝘀-𝗦𝗲𝗿𝗶𝗳."""
    out = []
    for c in text:
        code = ord(c)
        if 'a' <= c <= 'z': out.append(chr(0x1D5EE + code - ord('a')))
        elif 'A' <= c <= 'Z': out.append(chr(0x1D5D4 + code - ord('A')))
        elif '0' <= c <= '9': out.append(chr(0x1D7EC + code - ord('0')))
        else: out.append(c)
    return ''.join(out)

# Global pending-winner map: {owner_id: giveaway_id}
# Used when owner clicks "Set Winner" button in group → bot DMs owner for username
_pending_winners: dict[int, int] = {}

def make_participate_button(gw_id: int) -> InlineKeyboardButton:
    try:
        return InlineKeyboardButton(
            text="Participate",
            callback_data=f"gw_enter_{gw_id}",
            icon_custom_emoji_id="5222277290989218550",  # star_eyes
        )
    except Exception:
        return InlineKeyboardButton(
            text="🎁 Participate",
            callback_data=f"gw_enter_{gw_id}",
        )

# ═════════════════════════════════════════════════════════════════════════
# DATABASE MODELS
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

class AnnounceChannel(Base):
    __tablename__ = "announce_channel"
    id = Column(Integer, primary_key=True)
    chat_id = Column(BigInteger, nullable=False)
    title = Column(String(256))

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

engine = create_async_engine(DATABASE_URL, echo=False, future=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def init_db():
    """Create tables + auto-migrate any missing columns on existing DBs."""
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
            try:
                await conn.execute(sql_text(ddl))
            except Exception:
                pass

# ═════════════════════════════════════════════════════════════════════════
# HELPERS
# ═════════════════════════════════════════════════════════════════════════
DURATION_RE = re.compile(r"^(\d+)([smhd])$")

def parse_duration(text: str) -> int:
    if not text: return 0
    m = DURATION_RE.match(text.strip().lower())
    if not m: return 0
    n, u = int(m.group(1)), m.group(2)
    return n * {"s":1,"m":60,"h":3600,"d":86400}[u]

def render_template(tpl, member=None, chat=None, count=0):
    mention = member.mention_html() if member else ""
    fname = html.escape(member.first_name or "") if member else ""
    uname = f"@{member.username}" if (member and member.username) else "—"
    cname = html.escape(chat.title or "") if chat else ""
    return (tpl.replace("{mention}", mention).replace("{first_name}", fname)
               .replace("{username}", uname).replace("{chat_name}", cname)
               .replace("{member_count}", str(count)))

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

async def user_in_channel(bot, chat_id, user_id) -> tuple[bool, bool]:
    """
    Returns (is_member, checked_ok).
    - is_member: True if user confirmed as member
    - checked_ok: True if we could actually check
    If bot cannot check (not admin in channel), we return (True, False) to be lenient.
    """
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return (m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR), True)
    except Exception:
        return (True, False)  # unknown → be lenient

async def send_welcome(bot, chat, grp, user, count):
    tpl = grp.welcome_text or DEFAULT_WELCOME
    text = render_template(tpl, member=user, chat=chat, count=count)
    kb = None
    if grp.welcome_button_text and grp.welcome_button_url:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text=grp.welcome_button_text,
                url=grp.welcome_button_url,
            )
        ]])
    try:
        await bot.send_message(chat.id, text, reply_markup=kb)
    except Exception:
        pass

# ═════════════════════════════════════════════════════════════════════════
# ROUTER + HANDLERS
# ═════════════════════════════════════════════════════════════════════════
router = Router()

DEFAULT_WELCOME = (
    f"{ce('crown')} <b>Welcome to {{chat_name}}</b> {ce('crown')}\n\n"
    f"{ce('star_eyes')} {{mention}} just joined us! {ce('star_eyes')}\n\n"
    f"{ce('ring')} <b>Name:</b> {{first_name}}\n"
    f"{ce('heart')} <b>Username:</b> {{username}}\n"
    f"{ce('sparkle')} <b>Member #</b>{{member_count}}\n\n"
    f"{ce('flower')} We're so happy to have you here!\n"
    f"{ce('star')} Check our giveaways with /help\n\n"
    f"{ce('crown')} <b>Enjoy your stay!</b> {ce('crown')}"
)
DEFAULT_LEAVE = (
    f"{ce('white_heart')} <b>{{first_name}}</b> has left the group.\n"
    f"{ce('rose')} We'll miss you — members now: {{member_count}}"
)

class OwnerSG(StatesGroup):
    waiting_welcome = State()
    waiting_leave = State()

class GiveawayFlow(StatesGroup):
    waiting_title = State()
    waiting_description = State()
    waiting_prize = State()
    waiting_host = State()
    waiting_rules = State()

async def _intercept_cancel(message: Message, state: FSMContext) -> bool:
    if not (message.text and message.text.startswith("/")):
        return False
    if (message.text or "").strip().lower().startswith("/cancel"):
        await state.clear()
        _pending_winners.pop(message.from_user.id, None)
        await message.answer(f"{ce('check')} Cancelled.")
        return True
    await message.answer(
        f"{ce('star')} You are in the middle of a flow.\n"
        f"Send your response, or type /cancel to abort."
    )
    return True

# ─── /start ────────────────────────────────────────────────────────────────
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    _pending_winners.pop(message.from_user.id, None)
    args = command.args or ""

    # ── showref — from "Open Bot in PM" button after clicking Participate ──
    if args == "showref":
        async with SessionLocal() as s:
            giveaways = (await s.execute(
                select(Giveaway).where(Giveaway.is_active == True)
                .order_by(Giveaway.id.desc()).limit(10)
            )).scalars().all()
            if not giveaways:
                return await message.answer(
                    f"{ce('star')} No active giveaways right now."
                )
            me = await message.bot.get_me()
            text = f"{ce('star')} <b>Your Referral Links</b>\n\n"
            for g in giveaways:
                refs = (await s.execute(select(func.count(Referral.id)).where(
                    Referral.giveaway_id == g.id,
                    Referral.referrer_id == message.from_user.id,
                ))).scalar() or 0
                link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
                text += (f"{ce('crown')} <b>#{g.id} {html.escape(g.title or '')}</b>\n"
                         f"  {ce('ring')} Prize: {html.escape(g.prize or '')}\n"
                         f"  {ce('sparkle')} Referrals: <b>{refs}</b> / {g.required_referrals}\n"
                         f"  {ce('heart')} <code>{link}</code>\n\n")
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
        text += f"\n\n{ce('ring')} <b>Owner panel:</b> /panel"
    await message.answer(text)

# ─── /help ────────────────────────────────────────────────────────────────
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(
            f"{ce('crown')} <b>Group Commands</b>\n\n"
            f"{ce('sparkle')} <b>Giveaway</b>\n"
            f"/ngst — start new giveaway (5-step flow)\n"
            f"/glist — list & manage giveaways\n"
            f"/setmm &lt;number&gt; — set min referrals (admin)\n"
            f"/rwin — announce winner (any admin)\n\n"
            f"{ce('star')} <b>Group management</b>\n"
            f"/promote — reply to promote to admin\n"
            f"/demote — reply to demote\n"
            f"/stag &lt;text&gt; — reply to tag a member\n"
            f"/admins — list group admins\n\n"
            f"{ce('heart')} <b>Moderation</b>\n"
            f"/ban · /unban · /kick · /dban · /mute [10m] · /unmute\n"
            f"/warn · /warnings · /resetwarns · /warnlimit\n"
            f"/pin · /unpin · /del"
        )
    else:
        await message.answer(
            f"{ce('star')} <b>Commands</b>\n\n"
            f"{ce('heart')} /myref — get your referral links\n"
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
        ch = (await s.execute(select(AnnounceChannel))).scalar_one_or_none()
    ch_info = (f"<b>{html.escape(ch.title or '')}</b> (<code>{ch.chat_id}</code>)"
               if ch else "❌ Not set")
    await message.answer(
        f"{ce('crown')} <b>Owner Panel</b> {ce('crown')}\n\n"
        f"{ce('sparkle')} Users: <b>{u}</b> · Groups: <b>{g}</b>\n"
        f"{ce('star')} Active giveaways: <b>{gw}</b> · Participants: <b>{p}</b>\n"
        f"{ce('ring')} Announcement channel: {ch_info}\n\n"
        f"{ce('crown')} <b>Setup</b>\n"
        f"/setchannel &lt;@channel|chat_id&gt;\n\n"
        f"{ce('star')} <b>Giveaway</b>\n"
        f"/ngst · /glist · /setmm · /setwin · /rwin\n\n"
        f"{ce('heart')} <b>Welcome</b>\n"
        f"/setwelcome · /welcome · /resetwelcome · /welcomeon|off\n"
        f"/swmsj &lt;text&gt; | &lt;url&gt; — set welcome button\n"
        f"/rwmsj — remove welcome button\n\n"
        f"{ce('white_heart')} <b>Leave</b>\n"
        f"/setleave · /leave · /resetleave · /leaveon|off\n\n"
        f"{ce('bow')} <b>Force-Join</b>\n"
        f"/addforcejoin · /removeforcejoin · /listforcejoin\n"
        f"/forcejoinon|off &lt;group_id&gt;"
    )

# ─── /setchannel (owner) ───────────────────────────────────────────────────
@router.message(Command("setchannel"))
async def set_channel(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args:
        return await message.answer(
            f"{ce('star')} Usage: <code>/setchannel &lt;@username|chat_id&gt;</code>\n\n"
            f"{ce('heart')} Bot must be <b>admin</b> in the channel with <b>Post Messages</b> right."
        )
    try:
        chat = await message.bot.get_chat(args if args.startswith("@") else int(args))
    except Exception as e:
        return await message.answer(
            f"{ce('check')} <b>Cannot access channel.</b>\n\n"
            f"{ce('star')} Make sure:\n"
            f"• Bot is <b>admin</b> in the channel\n"
            f"• Channel username is correct\n"
            f"• Channel is public (or use numeric chat_id)\n\n"
            f"<i>Error: {html.escape(str(e))}</i>"
        )
    async with SessionLocal() as s:
        await s.execute(delete(AnnounceChannel))
        s.add(AnnounceChannel(chat_id=chat.id, title=chat.title or str(chat.id)))
        await s.commit()
    # Try verify posting permission
    me = await message.bot.get_me()
    try:
        m = await message.bot.get_chat_member(chat.id, me.id)
        can_post = getattr(m, "can_post_messages", None)
        if can_post is False:
            return await message.answer(
                f"{ce('check')} Channel saved but bot <b>cannot post</b>.\n"
                f"{ce('star')} Please give bot <b>Post Messages</b> right in the channel."
            )
    except Exception:
        pass
    await message.answer(
        f"{ce('check')} Announcement channel set: <b>{html.escape(chat.title or str(chat.id))}</b>\n"
        f"{ce('sparkle')} Bot has posting rights {ce('check')}"
    )

# ─── /ngst — 5-step giveaway flow ──────────────────────────────────────────
@router.message(Command("ngst"))
async def cmd_ngst(message: Message, state: FSMContext):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /ngst in a group.")
    if not await is_admin(message):
        return await message.answer(f"{ce('check')} Group admins only.")
    async with SessionLocal() as s:
        ch = (await s.execute(select(AnnounceChannel))).scalar_one_or_none()
    if not ch:
        return await message.answer(
            f"{ce('check')} No announcement channel set. Owner must run /setchannel first."
        )
    await state.clear()
    await state.update_data(group_chat_id=message.chat.id,
                            admin_id=message.from_user.id)
    await state.set_state(GiveawayFlow.waiting_title)
    await message.answer(
        f"{ce('star')} <b>New Giveaway · Step 1/5 — Title</b>\n\n"
        f"{ce('sparkle')} Send the <b>title</b> of the giveaway.\n"
        f"Example: <i>Big iPhone 15 Giveaway</i>\n\n"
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
        return await message.answer("❌ Title can't be empty.")
    await state.update_data(title=title)
    await state.set_state(GiveawayFlow.waiting_description)
    await message.answer(
        f"{ce('star')} <b>Step 2/5 — Description</b>\n\n"
        f"{ce('flower')} Send a short <b>description</b>.\n"
        f"Example: <i>Win an iPhone 15 by inviting 3 friends!</i>\n\n"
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
        return await message.answer("❌ Description can't be empty.")
    await state.update_data(description=desc)
    await state.set_state(GiveawayFlow.waiting_prize)
    await message.answer(
        f"{ce('ring')} <b>Step 3/5 — Prize</b>\n\n"
        f"{ce('crown')} How much is the giveaway worth?\n"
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
        return await message.answer("❌ Prize can't be empty.")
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
        return await message.answer("❌ Host username can't be empty.")
    if not host.startswith("@"):
        host = "@" + host
    await state.update_data(host=host)
    await state.set_state(GiveawayFlow.waiting_rules)
    await message.answer(
        f"{ce('star')} <b>Step 5/5 — Rules</b>\n\n"
        f"{ce('sparkle')} Send the <b>rules</b> of this giveaway.\n"
        f"Example: <i>Join our channel, invite 3 friends, no bots.</i>\n\n"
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
        ch = (await s.execute(select(AnnounceChannel))).scalar_one_or_none()
        if not ch:
            return await message.answer("No announcement channel configured.")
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
        announce_id = ch.chat_id
        announce_title = ch.title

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
        await message.bot.send_message(announce_id, channel_text, reply_markup=kb)
    except Exception as e:
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one()
            gw.is_active = False
            await s.commit()
        return await message.answer(
            f"{ce('check')} Could not post to channel: <code>{html.escape(str(e))}</code>\n"
            f"{ce('star')} Bot must be admin in <b>{html.escape(announce_title or '')}</b> "
            f"with <b>Post Messages</b> permission."
        )

    await message.answer(
        f"{ce('check')} Giveaway <b>#{gw_id}</b> announced in "
        f"<b>{html.escape(announce_title or '')}</b>!\n\n"
        f"{ce('star')} <b>Title:</b> {html.escape(data['title'])}\n"
        f"{ce('ring')} <b>Prize:</b> {html.escape(data['prize'])}\n"
        f"{ce('crown')} <b>Host:</b> {html.escape(data['host'])}\n\n"
        f"{ce('sparkle')} Change min referrals with <code>/setmm &lt;n&gt;</code>"
    )

# ─── /glist — manage giveaways ─────────────────────────────────────────────
async def _build_glist(msg_or_cb):
    chat = msg_or_cb.chat if isinstance(msg_or_cb, Message) else msg_or_cb.message.chat
    uid = msg_or_cb.from_user.id
    is_private = chat.type == "private"
    async with SessionLocal() as s:
        if is_private:
            if uid != OWNER_ID:
                return "Owner only.", InlineKeyboardMarkup(inline_keyboard=[])
            gws = (await s.execute(select(Giveaway).order_by(Giveaway.id.desc()).limit(20))).scalars().all()
        else:
            gws = (await s.execute(
                select(Giveaway).where(Giveaway.group_chat_id == chat.id)
                .order_by(Giveaway.id.desc()).limit(20)
            )).scalars().all()
        if not gws:
            return (f"{ce('star')} No giveaways yet.\n\nStart one with /ngst in a group.",
                    InlineKeyboardMarkup(inline_keyboard=[]))
        text = f"{ce('crown')} <b>Giveaways</b> {ce('crown')}\n\n"
        for g in gws:
            status = f"{ce('check2')} Active" if g.is_active else f"{ce('black_heart3')} Ended"
            title = html.escape(g.title or "?")
            prize = html.escape((g.prize or "?")[:40])
            host = html.escape(g.host_username or "—")
            winner = f" · {ce('crown')} @{g.winner_username}" if g.winner_username else ""
            text += (f"{ce('sparkle')} <b>#{g.id}</b> · {title}\n"
                     f"  {status} · {g.required_referrals} refs · {ce('ring')} {prize} · {ce('crown')} {host}{winner}\n\n")
        buttons = []
        for g in gws[:8]:
            icon = "🟢" if g.is_active else "🔴"
            buttons.append([InlineKeyboardButton(
                text=f"{icon} #{g.id} · {(g.title or '')[:28]}",
                callback_data=f"glist_manage_{g.id}",
            )])
        return text, InlineKeyboardMarkup(inline_keyboard=buttons)

@router.message(Command("glist"))
async def cmd_glist(message: Message):
    if message.chat.type in ("group", "supergroup"):
        if not await is_admin(message) and message.from_user.id != OWNER_ID:
            return await message.answer(f"{ce('check')} Admin only.")
    elif message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    text, kb = await _build_glist(message)
    await message.answer(text, reply_markup=kb if kb.inline_keyboard else None)

@router.callback_query(F.data == "glist_back")
async def glist_back(cb: CallbackQuery):
    chat = cb.message.chat
    if chat.type in ("group", "supergroup"):
        if not await is_admin(cb.message, cb.from_user.id) and cb.from_user.id != OWNER_ID:
            return await cb.answer("Admin only.", show_alert=True)
    elif cb.from_user.id != OWNER_ID:
        return await cb.answer("Owner only.", show_alert=True)
    text, kb = await _build_glist(cb.message)
    try: await cb.message.edit_text(text, reply_markup=kb if kb.inline_keyboard else None)
    except Exception: await cb.message.answer(text, reply_markup=kb if kb.inline_keyboard else None)
    await cb.answer()

@router.callback_query(F.data.startswith("glist_manage_"))
async def glist_manage(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found.", show_alert=True)
        parts = (await s.execute(
            select(func.count(Participant.id)).where(Participant.giveaway_id == gw_id)
        )).scalar() or 0
        winners = (await s.execute(select(Winner).where(Winner.giveaway_id == gw_id))).scalars().all()
    text = (f"{ce('star')} <b>Giveaway #{gw_id}</b>\n\n"
            f"{ce('sparkle')} <b>Title:</b> {html.escape(gw.title or '?')}\n"
            f"{ce('flower')} <b>Description:</b> {html.escape((gw.description or '—')[:200])}\n"
            f"{ce('ring')} <b>Prize:</b> {html.escape(gw.prize or '?')}\n"
            f"{ce('crown')} <b>Host:</b> {html.escape(gw.host_username or '—')}\n"
            f"{ce('star')} <b>Rules:</b> {html.escape((gw.rules or '—')[:200])}\n"
            f"{ce('check2')} <b>Status:</b> {'Active' if gw.is_active else 'Ended'}\n"
            f"{ce('heart')} <b>Participants:</b> {parts}\n"
            f"{ce('star2')} <b>Required referrals:</b> {gw.required_referrals}\n")
    if gw.winner_username: text += f"{ce('crown')} <b>Winner:</b> @{gw.winner_username}\n"
    if winners: text += f"{ce('star_eyes')} Random winners: {len(winners)}\n"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 Set Winner", callback_data=f"glist_setwin_{gw_id}"),
         InlineKeyboardButton(text="🎲 Random", callback_data=f"glist_random_{gw_id}")],
        [InlineKeyboardButton(text="👥 Participants", callback_data=f"glist_parts_{gw_id}"),
         InlineKeyboardButton(text="🛑 End", callback_data=f"glist_end_{gw_id}")],
        [InlineKeyboardButton(text="↩️ Back", callback_data="glist_back")],
    ])
    try: await cb.message.edit_text(text, reply_markup=kb)
    except Exception: await cb.message.answer(text, reply_markup=kb)
    await cb.answer()

@router.callback_query(F.data.startswith("glist_setwin_"))
async def glist_setwin(cb: CallbackQuery):
    if cb.from_user.id != OWNER_ID:
        return await cb.answer("👑 Owner only — only the main owner can set winners.", show_alert=True)
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw:
            return await cb.answer("Not found.", show_alert=True)
        gtitle = gw.title
    _pending_winners[cb.from_user.id] = gw_id
    try:
        await cb.bot.send_message(
            OWNER_ID,
            f"{ce('star')} <b>Set Winner — Giveaway #{gw_id}</b>\n"
            f"{ce('sparkle')} {html.escape(gtitle or '')}\n\n"
            f"{ce('heart')} Send the winner's username (e.g. <code>@username</code>)\n"
            f"{ce('check')} Type /cancel to abort.",
        )
        await cb.answer("✅ Check your PM for instructions", show_alert=True)
    except Exception as e:
        await cb.answer(
            f"❌ Could not DM you ({e}). Start the bot in PM first.",
            show_alert=True,
        )

@router.callback_query(F.data.startswith("glist_random_"))
async def glist_random(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found.", show_alert=True)
        if not gw.is_active: return await cb.answer("Already ended.", show_alert=True)
        parts = (await s.execute(
            select(Participant).where(Participant.giveaway_id == gw_id)
        )).scalars().all()
        eligible = []
        for p in parts:
            refs = (await s.execute(select(func.count(Referral.id)).where(
                Referral.giveaway_id == gw_id, Referral.referrer_id == p.user_id
            ))).scalar() or 0
            if refs >= gw.required_referrals: eligible.append(p)
        if not eligible:
            return await cb.answer("No eligible participants.", show_alert=True)
        winner = random.choice(eligible)
        s.add(Winner(giveaway_id=gw_id, user_id=winner.user_id, is_random=True))
        gw.is_active = False
        gw.ended_at = datetime.utcnow()
        await s.commit()
        winner_uid = winner.user_id
        gchat = gw.group_chat_id
        gtitle = gw.title
        gprize = gw.prize or "Reward"
        ghost = gw.host_username or "Admin"
    await cb.answer("✅ Random winner selected!", show_alert=True)
    await cb.message.answer(
        f"{ce('crown')} <b>Random Winner Selected</b> {ce('crown')}\n\n"
        f"{ce('sparkle')} Giveaway: <b>{html.escape(gtitle or '')}</b> (#{gw_id})\n"
        f"{ce('ring')} Prize: <b>{html.escape(gprize)}</b>\n"
        f"{ce('heart')} Winner ID: <code>{winner_uid}</code>\n"
        f"{ce('check2')} Selection: <b>Fair random</b>"
    )
    try:
        await cb.bot.send_message(winner_uid,
            f"{ce('crown')} <b>Congratulations!</b> {ce('crown')}\n\n"
            f"{ce('star_eyes')} You won <b>{html.escape(gtitle or '')}</b>!\n"
            f"{ce('ring')} Prize: <b>{html.escape(gprize)}</b>\n"
            f"{ce('heart')} DM {html.escape(ghost)} to claim your gift!")
    except Exception: pass
    try:
        await cb.bot.send_message(gchat,
            f"{ce('crown')} <b>Winner Selected!</b> {ce('crown')}\n"
            f"{ce('sparkle')} Giveaway: <b>{html.escape(gtitle or '')}</b>\n"
            f"{ce('heart')} The lucky user has been notified {ce('check2')}")
    except Exception: pass

@router.callback_query(F.data.startswith("glist_end_"))
async def glist_end(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw: return await cb.answer("Not found.", show_alert=True)
        gw.is_active = False
        gw.ended_at = datetime.utcnow()
        await s.commit()
    await cb.answer("Ended.", show_alert=True)
    try: await cb.message.edit_text(
        f"{ce('black_heart3')} Giveaway #{gw_id} ended."
    )
    except Exception: pass

@router.callback_query(F.data.startswith("glist_parts_"))
async def glist_parts(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    async with SessionLocal() as s:
        parts = (await s.execute(
            select(Participant).where(Participant.giveaway_id == gw_id)
            .order_by(Participant.id.desc()).limit(40)
        )).scalars().all()
        if not parts: return await cb.answer("No participants.", show_alert=True)
        user_ids = [p.user_id for p in parts]
        users = {}
        for u in (await s.execute(
            select(User).where(User.telegram_id.in_(user_ids))
        )).scalars().all(): users[u.telegram_id] = u
    text = f"{ce('star')} <b>Participants ({len(parts)})</b>\n\n"
    for p in parts:
        u = users.get(p.user_id)
        name = html.escape(u.first_name or str(p.user_id)) if u else str(p.user_id)
        uname = f" @{html.escape(u.username)}" if (u and u.username) else ""
        text += f"• {name}{uname} — <b>{p.referral_count}</b> refs\n"
    await cb.message.answer(text)
    await cb.answer()

# ─── /setwin — OWNER ONLY, confirmation in PM (private) ────────────────────
@router.message(Command("setwin"))
async def cmd_setwin(message: Message, command: CommandObject):
    is_owner = message.from_user.id == OWNER_ID

    if not is_owner:
        # In group: say nothing / silent (don't expose). In PM: reply.
        if message.chat.type == "private":
            return await message.answer(f"{ce('check')} Owner only.")
        else:
            try:
                await message.delete()
            except Exception:
                pass
            return

    args = (command.args or "").strip().split()
    if not args:
        usage = (
            f"{ce('star')} <b>Set Winner</b>\n\n"
            f"<b>In group:</b> <code>/setwin @username</code>\n"
            f"<b>Anywhere:</b> <code>/setwin &lt;giveaway_id&gt; @username</code>"
        )
        if message.chat.type == "private":
            await message.answer(usage)
        else:
            try: await message.delete()
            except Exception: pass
            await message.bot.send_message(OWNER_ID, usage)
        return

    if len(args) == 1:
        if args[0].isdigit():
            err = "❌ Username required after giveaway ID."
            if message.chat.type == "private":
                await message.answer(err)
            else:
                try: await message.delete()
                except Exception: pass
                await message.bot.send_message(OWNER_ID, err)
            return
        gw_id = None
        username = args[0].lstrip("@")
    elif len(args) >= 2 and args[0].isdigit():
        gw_id = int(args[0])
        username = args[1].lstrip("@")
    else:
        err = f"{ce('check')} Invalid usage. Try: /setwin @username"
        if message.chat.type == "private":
            await message.answer(err)
        else:
            try: await message.delete()
            except Exception: pass
            await message.bot.send_message(OWNER_ID, err)
        return

    if not username or username.startswith("/"):
        await message.bot.send_message(OWNER_ID, f"{ce('check')} Invalid username.")
        if message.chat.type != "private":
            try: await message.delete()
            except Exception: pass
        return

    async with SessionLocal() as s:
        if gw_id is not None:
            gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        else:
            if message.chat.type == "private":
                return await message.answer(
                    f"{ce('star')} In private chat, provide a giveaway ID:\n"
                    f"<code>/setwin &lt;giveaway_id&gt; @username</code>"
                )
            gw = (await s.execute(
                select(Giveaway).where(Giveaway.group_chat_id == message.chat.id)
                .order_by(Giveaway.id.desc()).limit(1)
            )).scalar_one_or_none()

        if not gw:
            await message.bot.send_message(OWNER_ID, f"{ce('check')} Giveaway not found.")
            if message.chat.type != "private":
                try: await message.delete()
                except Exception: pass
            return
        gw.winner_username = username
        await s.commit()
        gw_id_final = gw.id
        gw_title = gw.title

    # Confirmation ALWAYS goes to owner's PM
    try:
        await message.bot.send_message(
            OWNER_ID,
            f"{ce('check')} <b>Winner set (private)</b>\n\n"
            f"{ce('sparkle')} Giveaway: <b>#{gw_id_final}</b> · {html.escape(gw_title or '')}\n"
            f"{ce('crown')} Winner: <b>@{html.escape(username)}</b>\n\n"
            f"{ce('heart')} Any group admin can now run <b>/rwin</b> in the group to announce.",
        )
    except Exception:
        pass

    # Delete the /setwin command from group so members don't see it
    if message.chat.type != "private":
        try: await message.delete()
        except Exception: pass

# ─── /rwin — group admin or owner (premium announce + admin name + DM host) ─
@router.message(Command("rwin"))
async def cmd_rwin(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /rwin in the group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")

    args = (command.args or "").split()
    async with SessionLocal() as s:
        if args and args[0].isdigit():
            gw = (await s.execute(select(Giveaway).where(
                Giveaway.id == int(args[0]),
                Giveaway.group_chat_id == message.chat.id,
            ))).scalar_one_or_none()
        else:
            all_gws = (await s.execute(select(Giveaway).where(
                Giveaway.group_chat_id == message.chat.id,
            ).order_by(Giveaway.id.desc()).limit(20))).scalars().all()
            gw = next((g for g in all_gws if g.winner_username), None)

        if not gw or not gw.winner_username:
            return await message.answer(
                f"{ce('check')} No winner set for this group.\n"
                f"{ce('heart')} The main owner must set one with /setwin or /glist."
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

# ─── /setmm — minimum referrals ────────────────────────────────────────────
@router.message(Command("setmm"))
async def cmd_setmm(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /setmm in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")

    args = (command.args or "").strip().split()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Minimum Members</b>\n\n"
            f"<code>/setmm &lt;number&gt;</code> — latest active giveaway\n"
            f"<code>/setmm &lt;id&gt; &lt;number&gt;</code> — specific giveaway"
        )
    try:
        if len(args) >= 2 and args[0].isdigit():
            gw_id = int(args[0]); new_count = int(args[1])
        else:
            gw_id = None; new_count = int(args[0])
    except ValueError:
        return await message.answer("❌ Number numeric hona chahiye.")
    if new_count < 0:
        return await message.answer("❌ 0 ya usse zyada hona chahiye.")

    async with SessionLocal() as s:
        if gw_id is not None:
            gw = (await s.execute(select(Giveaway).where(
                Giveaway.id == gw_id, Giveaway.group_chat_id == message.chat.id
            ))).scalar_one_or_none()
        else:
            gw = (await s.execute(select(Giveaway).where(
                Giveaway.group_chat_id == message.chat.id,
                Giveaway.is_active == True,
            ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()

        if not gw:
            return await message.answer("❌ No active giveaway in this group.")
        old_count = gw.required_referrals
        gw.required_referrals = new_count
        await s.commit()
        gw_id_final = gw.id
        gw_title = gw.title

    extra = (f"{ce('star')} Now <b>anyone</b> can participate."
             if new_count == 0
             else f"{ce('star')} Users must invite <b>{new_count} new members</b>.")
    await message.answer(
        f"{ce('check')} <b>Minimum members updated</b>\n\n"
        f"{ce('sparkle')} Giveaway: <b>#{gw_id_final}</b> · {html.escape(gw_title or '')}\n"
        f"{ce('heart')} Required: <b>{old_count}</b> → <b>{new_count}</b>\n\n{extra}"
    )

# ─── /promote ──────────────────────────────────────────────────────────────
@router.message(Command("promote"))
async def cmd_promote(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /promote in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message:
        return await message.answer(
            f"{ce('check')} Reply to a member's message with /promote"
        )
    target = message.reply_to_message.from_user
    if target.id == message.bot.id:
        return await message.reply("❌ Can't promote myself.")
    if target.id == message.from_user.id:
        return await message.reply("❌ Can't promote yourself.")
    try:
        await message.bot.promote_chat_member(
            chat_id=message.chat.id,
            user_id=target.id,
            can_manage_chat=True,
            can_delete_messages=True,
            can_manage_video_chats=True,
            can_restrict_members=True,
            can_promote_members=True,
            can_change_info=True,
            can_invite_users=True,
            can_pin_messages=True,
        )
    except Exception as e:
        return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(
        f"{ce('crown')} <b>Promoted to Admin</b> {ce('crown')}\n\n"
        f"{ce('star')} {target.mention_html()}\n"
        f"{ce('heart')} By {message.from_user.mention_html()}\n\n"
        f"{ce('check')} Full admin rights granted."
    )

@router.message(Command("demote"))
async def cmd_demote(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /demote in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message:
        return await message.answer(
            f"{ce('check')} Reply to an admin's message with /demote"
        )
    target = message.reply_to_message.from_user
    if target.id == message.bot.id:
        return await message.reply("❌ Can't demote myself.")
    try:
        await message.bot.promote_chat_member(
            chat_id=message.chat.id,
            user_id=target.id,
            can_manage_chat=False,
            can_delete_messages=False,
            can_manage_video_chats=False,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
        )
    except Exception as e:
        return await message.reply(f"❌ Failed: <code>{html.escape(str(e))}</code>")
    await message.answer(
        f"{ce('check')} <b>Demoted</b>\n\n"
        f"{ce('star')} {target.mention_html()}\n"
        f"{ce('heart')} By {message.from_user.mention_html()}"
    )

# ─── /stag ─────────────────────────────────────────────────────────────────
@router.message(Command("stag"))
async def cmd_stag(message: Message, command: CommandObject):
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /stag in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")
    if not message.reply_to_message:
        return await message.answer(
            f"{ce('check')} Reply to a message with <code>/stag &lt;text&gt;</code>"
        )
    text = (command.args or "").strip()
    if not text:
        return await message.answer(
            f"{ce('star')} Usage: reply then <code>/stag &lt;your text&gt;</code>"
        )
    target = message.reply_to_message.from_user
    try:
        await message.answer(f"{text}\n\n{target.mention_html()}")
    except Exception as e:
        await message.reply(f"❌ Failed: {html.escape(str(e))}")

# ─── Welcome / Leave ───────────────────────────────────────────────────────
@router.message(Command("setwelcome"))
async def set_welcome(message: Message, command: CommandObject, state: FSMContext):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /setwelcome <chat_id>")
    await state.update_data(chat_id=int(args[0]))
    await state.set_state(OwnerSG.waiting_welcome)
    await message.answer(f"Send the welcome template for <code>{args[0]}</code>.\n"
                         f"Placeholders: {{mention}} {{first_name}} {{username}} {{chat_name}} {{member_count}}")

@router.message(OwnerSG.waiting_welcome)
async def save_welcome(message: Message, state: FSMContext):
    if message.from_user.id != OWNER_ID: return
    data = await state.get_data(); chat_id = data["chat_id"]; await state.clear()
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == chat_id))).scalar_one_or_none()
        if not grp: return await message.answer("Group not found.")
        grp.welcome_text = message.html_text; grp.welcome_on = True; await s.commit()
    await message.answer(f"{ce('check')} Welcome saved.")

@router.message(Command("welcome"))
async def preview_welcome(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /welcome <chat_id>")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == int(args[0])))).scalar_one_or_none()
        if not grp: return await message.answer("Group not found.")
        tpl = grp.welcome_text or DEFAULT_WELCOME
    await message.answer("Preview:\n\n" + render_template(tpl, member=message.from_user))

@router.message(Command("resetwelcome"))
async def reset_welcome(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == int(args[0])))).scalar_one_or_none()
        if grp: grp.welcome_text = None; await s.commit()
    await message.answer(f"{ce('check')} Welcome reset.")

@router.message(Command("welcomeon"))
async def welcome_on(message: Message, command: CommandObject):
    await _toggle(message, command, "welcome", True)
@router.message(Command("welcomeoff"))
async def welcome_off(message: Message, command: CommandObject):
    await _toggle(message, command, "welcome", False)
@router.message(Command("leaveon"))
async def leave_on(message: Message, command: CommandObject):
    await _toggle(message, command, "leave", True)
@router.message(Command("leaveoff"))
async def leave_off(message: Message, command: CommandObject):
    await _toggle(message, command, "leave", False)

async def _toggle(message, command, field, on):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").split()
    if not args: return await message.answer(f"Usage: /{field}{'on' if on else 'off'} <chat_id>")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == int(args[0])))).scalar_one_or_none()
        if not grp: return await message.answer("Group not found.")
        setattr(grp, f"{field}_on", on); await s.commit()
    await message.answer(f"{ce('check')} {field.title()} {'enabled' if on else 'disabled'}.")

@router.message(Command("setleave"))
async def set_leave(message: Message, command: CommandObject, state: FSMContext):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /setleave <chat_id>")
    await state.update_data(chat_id=int(args[0]))
    await state.set_state(OwnerSG.waiting_leave)
    await message.answer(f"Send leave template for <code>{args[0]}</code>.")

@router.message(OwnerSG.waiting_leave)
async def save_leave(message: Message, state: FSMContext):
    if message.from_user.id != OWNER_ID: return
    data = await state.get_data(); chat_id = data["chat_id"]; await state.clear()
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == chat_id))).scalar_one_or_none()
        if not grp: return await message.answer("Group not found.")
        grp.leave_text = message.html_text; grp.leave_on = True; await s.commit()
    await message.answer(f"{ce('check')} Leave saved.")

@router.message(Command("leave"))
async def preview_leave(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /leave <chat_id>")
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == int(args[0])))).scalar_one_or_none()
        if not grp: return await message.answer("Group not found.")
        tpl = grp.leave_text or DEFAULT_LEAVE
    await message.answer("Preview:\n\n" + render_template(tpl, member=message.from_user))

@router.message(Command("resetleave"))
async def reset_leave(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return
    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == int(args[0])))).scalar_one_or_none()
        if grp: grp.leave_text = None; await s.commit()
    await message.answer(f"{ce('check')} Leave reset.")

# ─── /swmsj & /rwmsj — Welcome Message Button ──────────────────────────────
@router.message(Command("swmsj"))
async def cmd_swmsj(message: Message, command: CommandObject):
    """Set Welcome Message button (with URL).
    Format (in group):  /swmsj <text> | <url>
    Format (in PM):     /swmsj <chat_id> <text> | <url>
    """
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")

    args = (command.args or "").strip()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Welcome Message Button</b>\n\n"
            f"{ce('heart')} <b>In group:</b>\n"
            f"<code>/swmsj &lt;text&gt; | &lt;url&gt;</code>\n\n"
            f"{ce('heart')} <b>In PM:</b>\n"
            f"<code>/swmsj &lt;chat_id&gt; &lt;text&gt; | &lt;url&gt;</code>\n\n"
            f"{ce('sparkle')} <b>Examples:</b>\n"
            f"<code>/swmsj Join Channel | https://t.me/mychannel</code>\n"
            f"<code>/swmsj -1001234567890 Join Channel | https://t.me/mychannel</code>\n\n"
            f"{ce('star')} Remove with <code>/rwmsj</code>"
        )

    chat_id = None
    if message.chat.type == "private":
        first = args.split(maxsplit=1)
        if len(first) < 2 or not first[0].lstrip("-").isdigit():
            return await message.answer(
                f"{ce('check')} In PM, provide chat_id first:\n"
                f"<code>/swmsj &lt;chat_id&gt; &lt;text&gt; | &lt;url&gt;</code>"
            )
        chat_id = int(first[0])
        args = first[1]
    else:
        chat_id = message.chat.id

    if "|" not in args:
        return await message.answer(
            f"{ce('check')} Invalid format.\n"
            f"<code>/swmsj &lt;text&gt; | &lt;url&gt;</code>"
        )

    parts = args.split("|", 1)
    button_text = parts[0].strip()[:120]
    button_url = parts[1].strip()[:512]

    if not button_text or not button_url:
        return await message.answer(f"{ce('check')} Both text and URL are required.")

    if button_url.startswith("t.me/") or button_url.startswith("telegram.me/"):
        button_url = "https://" + button_url

    if not button_url.startswith(("http://", "https://")):
        return await message.answer(
            f"{ce('check')} URL must start with <code>http://</code>, "
            f"<code>https://</code>, or <code>t.me/</code>"
        )

    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == chat_id))).scalar_one_or_none()
        if not grp:
            return await message.answer(f"❌ Group <code>{chat_id}</code> not found.")
        grp.welcome_button_text = button_text
        grp.welcome_button_url = button_url
        await s.commit()

    await message.answer(
        f"{ce('check')} <b>Welcome button saved</b>\n\n"
        f"{ce('sparkle')} Group: <code>{chat_id}</code>\n"
        f"{ce('heart')} Button: <b>{html.escape(button_text)}</b>\n"
        f"{ce('star')} URL: <code>{html.escape(button_url)}</code>\n\n"
        f"{ce('crown')} Button will appear on every welcome message!"
    )

@router.message(Command("rwmsj"))
async def cmd_rwmsj(message: Message, command: CommandObject):
    """Remove Welcome Message button."""
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")

    args = (command.args or "").strip()
    if message.chat.type == "private":
        if not args or not args.lstrip("-").isdigit():
            return await message.answer(
                f"{ce('star')} Usage: <code>/rwmsj &lt;chat_id&gt;</code> (in PM)\n"
                f"{ce('heart')} Or run in the group itself."
            )
        chat_id = int(args)
    else:
        chat_id = message.chat.id

    async with SessionLocal() as s:
        grp = (await s.execute(select(Group).where(Group.chat_id == chat_id))).scalar_one_or_none()
        if not grp:
            return await message.answer(f"❌ Group <code>{chat_id}</code> not found.")
        grp.welcome_button_text = None
        grp.welcome_button_url = None
        await s.commit()

    await message.answer(f"{ce('check')} Welcome button removed for group <code>{chat_id}</code>.")

# ─── Force Join ────────────────────────────────────────────────────────────
@router.message(Command("addforcejoin"))
async def add_fj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args:
        return await message.answer(
            f"{ce('star')} Usage: <code>/addforcejoin &lt;@username|chat_id&gt;</code>\n\n"
            f"{ce('heart')} Bot must be <b>admin</b> in the channel to check memberships."
        )
    try:
        chat = await message.bot.get_chat(args if args.startswith("@") else int(args))
    except Exception as e:
        return await message.answer(
            f"{ce('check')} <b>Cannot access channel.</b>\n\n"
            f"{ce('star')} Make sure:\n"
            f"• Bot is <b>admin</b> in the channel\n"
            f"• Username is correct (public channel)\n"
            f"• Or use numeric chat_id\n\n"
            f"<i>Error: {html.escape(str(e))}</i>"
        )
    async with SessionLocal() as s:
        exists = (await s.execute(
            select(ForceJoinChannel).where(ForceJoinChannel.chat_id == chat.id)
        )).scalar_one_or_none()
        if exists: return await message.answer("Already added.")
        s.add(ForceJoinChannel(chat_id=chat.id, title=chat.title or str(chat.id),
                               username=chat.username and f"@{chat.username}"))
        await s.commit()
    await message.answer(
        f"{ce('check')} Added <b>{html.escape(chat.title or '')}</b> to force-join."
    )

@router.message(Command("removeforcejoin"))
async def remove_fj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /removeforcejoin <chat_id>")
    async with SessionLocal() as s:
        await s.execute(delete(ForceJoinChannel).where(ForceJoinChannel.chat_id == int(args[0])))
        await s.commit()
    await message.answer(f"{ce('check')} Removed.")

@router.message(Command("listforcejoin"))
async def list_fj(message: Message):
    if message.from_user.id != OWNER_ID: return
    async with SessionLocal() as s:
        rows = (await s.execute(select(ForceJoinChannel))).scalars().all()
    if not rows: return await message.answer("Empty.")
    text = f"{ce('crown')} <b>Force-Join Channels</b>\n\n"
    for r in rows:
        text += f"• <b>{html.escape(r.title or '')}</b> (<code>{r.chat_id}</code>)\n"
    await message.answer(text)

@router.message(Command("forcejoinon"))
async def fj_on(message: Message, command: CommandObject):
    await _fj_toggle(message, command, True)
@router.message(Command("forcejoinoff"))
async def fj_off(message: Message, command: CommandObject):
    await _fj_toggle(message, command, False)

async def _fj_toggle(message, command, on):
    if message.from_user.id != OWNER_ID: return
    args = (command.args or "").split()
    if not args: return await message.answer("Usage: /forcejoinon|off <group_chat_id>")
    chat_id = int(args[0])
    async with SessionLocal() as s:
        if on:
            chans = (await s.execute(select(ForceJoinChannel))).scalars().all()
            if not chans: return await message.answer("Add channels first.")
            existing = (await s.execute(
                select(GroupForceJoin).where(GroupForceJoin.group_chat_id == chat_id)
            )).scalars().all()
            if not existing:
                for ch in chans:
                    s.add(GroupForceJoin(group_chat_id=chat_id,
                                         channel_chat_id=ch.chat_id,
                                         channel_username=ch.username))
        else:
            await s.execute(delete(GroupForceJoin).where(GroupForceJoin.group_chat_id == chat_id))
        await s.commit()
    await message.answer(
        f"{ce('check')} Force-join {'enabled' if on else 'disabled'} for {chat_id}."
    )

# ─── Group events ──────────────────────────────────────────────────────────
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
        f"{ce('star')} Target: {t.mention_html()}\n"
        f"{ce('crown')} Admin: {message.from_user.mention_html()}\n"
        f"{ce('heart')} Reason: {r or '—'}"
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
        limit = grp.warn_limit if grp else 3; action = grp.warn_action if grp else "kick"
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

# ─── Referral commands ─────────────────────────────────────────────────────
@router.message(Command("myref"))
async def my_ref_list(message: Message):
    if message.chat.type != "private":
        return await message.answer(f"{ce('star')} Use /myref in private chat.")
    async with SessionLocal() as s:
        giveaways = (await s.execute(
            select(Giveaway).where(Giveaway.is_active == True).order_by(Giveaway.id.desc()).limit(10)
        )).scalars().all()
        if not giveaways:
            return await message.answer(f"{ce('star')} No active giveaways right now.")
        me = await message.bot.get_me()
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
        await message.answer(text)

@router.message(F.text.regexp(r"^/myref_(\d+)$"))
async def my_ref_single(message: Message):
    try: gw_id = int(message.text.split("_")[1])
    except (IndexError, ValueError): return
    me = await message.bot.get_me()
    link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{gw_id}"
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active: return await message.answer("Not found or ended.")
        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == message.from_user.id
        ))).scalar() or 0
    await message.answer(
        f"{ce('star')} <b>Your link for #{gw_id}</b>\n\n<code>{link}</code>\n\n"
        f"{ce('sparkle')} Referrals: <b>{refs}</b> / {gw.required_referrals}"
    )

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

        # ── Force-join check (lenient if bot can't verify) ──
        fj = (await s.execute(select(GroupForceJoin).where(
            GroupForceJoin.group_chat_id == gw.group_chat_id
        ))).scalars().all()
        missing_channels = []
        for r in fj:
            is_member, checked_ok = await user_in_channel(cb.bot, r.channel_chat_id, uid)
            if checked_ok and not is_member:
                missing_channels.append(r)
        if missing_channels:
            join_btns = []
            for r in missing_channels:
                if r.channel_username:
                    join_btns.append([InlineKeyboardButton(
                        text=f"📢 Join {r.channel_username}",
                        url=f"https://t.me/{r.channel_username.lstrip('@')}",
                    )])
            await cb.answer(
                "❌ Please join the required channels first!",
                show_alert=True,
            )
            try:
                await cb.bot.send_message(
                    uid,
                    f"{ce('check')} <b>Join these channels first</b>\n\n"
                    f"{ce('star')} After joining, tap <b>Participate</b> again.",
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=join_btns) if join_btns else None,
                )
            except Exception: pass
            return

        # ── Referral check ──
        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == uid
        ))).scalar() or 0

        if refs < gw.required_referrals:
            need = gw.required_referrals
            kb = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="📩 Open Bot in PM", url=pm_link)
            ]])
            await cb.answer(
                f"❌ Your referrals are incomplete!\n\n"
                f"📊 Need: {need}\n"
                f"✅ You have: {refs}\n\n"
                f"📩 Open the bot in private chat to see your referral link.",
                show_alert=True,
            )
            # DM user with button to open bot
            try:
                await cb.bot.send_message(
                    uid,
                    f"{ce('star_eyes')} <b>Your referrals are incomplete!</b>\n\n"
                    f"{ce('sparkle')} Need: <b>{need}</b> referrals\n"
                    f"{ce('check2')} You have: <b>{refs}</b>\n\n"
                    f"{ce('heart')} To see your personal referral link and invite friends:\n\n"
                    f"{ce('flower')} <b>1.</b> Tap the button below to open the bot in private chat\n"
                    f"{ce('flower')} <b>2.</b> You'll see your unique link\n"
                    f"{ce('flower')} <b>3.</b> Share it with friends\n"
                    f"{ce('flower')} <b>4.</b> Come back and click Participate!",
                    reply_markup=kb,
                )
            except Exception:
                # User hasn't started the bot yet - that's fine, alert already shown
                pass
            return

        s.add(Participant(giveaway_id=gw_id, user_id=uid, referral_count=refs))
        await s.commit()
    await cb.answer("🎉 You're in! Good luck!", show_alert=True)

# ─── Owner PM handler for /glist Set Winner flow (must be LAST) ────────────
@router.message(F.chat.type == "private", ~F.text.startswith("/"))
async def owner_pm_pending_winner(message: Message):
    if message.from_user.id != OWNER_ID:
        return
    if message.from_user.id not in _pending_winners:
        return
    gw_id = _pending_winners.pop(message.from_user.id)
    username = (message.text or "").strip().lstrip("@")
    if not username:
        return await message.answer(f"{ce('check')} Invalid username. Try again.")
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw:
            return await message.answer(f"❌ Giveaway not found.")
        gw.winner_username = username
        await s.commit()
        gtitle = gw.title
    await message.answer(
        f"{ce('check')} <b>Winner set (private)</b>\n\n"
        f"{ce('sparkle')} Giveaway: <b>#{gw_id}</b> · {html.escape(gtitle or '')}\n"
        f"{ce('crown')} Winner: <b>@{html.escape(username)}</b>\n\n"
        f"{ce('heart')} Any group admin can now run <b>/rwin</b> in the group to announce."
    )

# ─── /cancel (state + pending winner) ──────────────────────────────────────
@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    cur = await state.get_state()
    if cur is not None:
        await state.clear()
        _pending_winners.pop(message.from_user.id, None)
        return await message.answer(f"{ce('check')} Cancelled.")
    if message.from_user.id in _pending_winners:
        _pending_winners.pop(message.from_user.id)
        return await message.answer(f"{ce('check')} Cancelled winner selection.")
    await message.answer(f"{ce('star')} Nothing to cancel.")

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
        return HTMLResponse(f"<h1>Template missing</h1><p>templates/index.html — {e}</p>")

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
                f'<div class="meta">🔗 <b>{g.required_referrals}</b> referrals required</div>'
                f'<div class="meta">📅 Started {_fmt(g.created_at)}</div>'
                f'</div>'
            )
        gw_html += '</div>'
    else:
        gw_html = '<div class="empty">No active giveaways right now.</div>'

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
                f'<div><b>🏆 {gname}</b>'
                f'{f" · 💰 {prize}" if prize else ""}</div>'
                f'<div class="muted">{name} {uname} · {sel} · {_fmt(w.selected_at)}</div>'
                f'</li>'
            )
        whtml += '</ul>'
    else:
        whtml = '<div class="empty">No winners yet — be the first!</div>'

    if users:
        uhtml = ('<table><thead><tr>'
                 '<th>Name</th><th>Username</th><th>Referrals</th>'
                 '<th>Entries</th><th>Joined</th>'
                 '</tr></thead><tbody>')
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
        ghtml = ('<table><thead><tr>'
                 '<th>Group</th><th>Welcome</th><th>Leave</th>'
                 '<th>Warn</th><th>Since</th>'
                 '</tr></thead><tbody>')
        for g in groups:
            ghtml += (
                f'<tr><td><b>{_esc(g.title or "Unknown")}</b></td>'
                f'<td>{"✅" if g.welcome_on else "❌"}</td>'
                f'<td>{"✅" if g.leave_on else "❌"}</td>'
                f'<td>{g.warn_limit}</td>'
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

    if not BOT_TOKEN:
        print("❌ BOT_TOKEN missing. Set it in Render → Environment.", flush=True)
        raise SystemExit(1)
    print(f"   TOKEN     : present (len={len(BOT_TOKEN)}, prefix={BOT_TOKEN[:10]}...)", flush=True)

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
    else:
        print("⚠️  Uvicorn did not report started within 10s", flush=True)

    try:
        await init_db()
        print("✅ Database ready", flush=True)
    except Exception as e:
        print(f"❌ DB init failed: {e}", flush=True)
        server_task.cancel()
        raise SystemExit(1)

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        me = await bot.get_me()
        print(f"✅ Bot verified: @{me.username} (id={me.id})", flush=True)
    except Exception as e:
        print(f"❌ Bot token INVALID or Telegram unreachable: {e}", flush=True)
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
        try:
            await server_task
        except Exception:
            pass


if __name__ == "__main__":
    asyncio.run(main())
