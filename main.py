"""
Premium Telegram Bot — Single File
==================================
pip install -r requirements.txt
BOT_TOKEN=xxxx python main.py

Env:
    BOT_TOKEN     required — Telegram bot token
    OWNER_ID      default 9281506951
    DATABASE_URL  default sqlite+aiosqlite:///./bot.db
    PORT          Render sets this automatically (do NOT set manually)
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
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

# ═════════════════════════════════════════════════════════════════════════
# CONFIG
# ═════════════════════════════════════════════════════════════════════════
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "9281506951"))
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bot.db")
# Render automatically provides PORT (usually 10000). Do NOT set WEB_PORT manually.
WEB_PORT = int(os.getenv("PORT") or os.getenv("WEB_PORT") or "8000")
TEMPLATES = Path(__file__).parent / "templates"

# ═════════════════════════════════════════════════════════════════════════
# CUSTOM EMOJIS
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
}
FALLBACKS = {
    "heart":"❤️","bow":"🎀","ring":"💍","cute":"🥰","star_eyes":"🤩",
    "white_heart":"🤍","moon":"🌙","crown":"👑","check":"✅",
    "black_heart":"🖤","cherry":"🍒","rose":"🌹","kiss":"😘",
    "strawberry":"🍓","star":"⭐","butterfly":"🦋",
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

def make_participate_button(gw_id: int) -> InlineKeyboardButton:
    """Premium emoji icon on button. Falls back to unicode emoji if unsupported."""
    try:
        return InlineKeyboardButton(
            text="Participate",
            callback_data=f"gw_enter_{gw_id}",
            icon_custom_emoji_id="5222277290989218550",  # star_eyes 💫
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
    prize = Column(Text)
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
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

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
    uname = f"@{member.username}" if (member and member.username) else ""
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

async def user_in_channel(bot, chat_id, user_id):
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (ChatMemberStatus.MEMBER, ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR)
    except Exception: return False

# ═════════════════════════════════════════════════════════════════════════
# ROUTER + HANDLERS
# ═════════════════════════════════════════════════════════════════════════
router = Router()

DEFAULT_WELCOME = (
    f"{ce('crown')} <b>Welcome to {{chat_name}}</b>\n\n"
    f"{{mention}} — {{first_name}} joined us {ce('heart')}\n"
    f"You are member #{{member_count}} — enjoy your stay!"
)
DEFAULT_LEAVE = (
    f"{ce('white_heart')} <b>{{first_name}}</b> left the group.\n"
    f"We'll miss you {ce('rose')} — members: {{member_count}}"
)

class OwnerSG(StatesGroup):
    waiting_welcome = State()
    waiting_leave = State()

class GiveawayFlow(StatesGroup):
    waiting_message = State()
    waiting_prize = State()

# ─── /start ────────────────────────────────────────────────────────────────
@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext):
    await state.clear()
    args = command.args or ""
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

    text = (f"{ce('crown')} <b>Welcome to Premium Bot</b>\n\n"
            f"{ce('star')} Giveaways · Group Management · Moderation\n")
    if ref_result:
        rid, gid, title, req = ref_result
        text += (f"\n{ce('star')} You joined via referral for "
                 f"<b>{html.escape(title)}</b> (#{gid}).\n"
                 f"To participate you need <b>{req} referrals</b>.\n"
                 f"Use /myref to see your links.")
    if message.from_user.id == OWNER_ID:
        text += f"\n\n{ce('ring')} <b>Owner:</b> /panel"
    await message.answer(text)

# ─── /help ────────────────────────────────────────────────────────────────
@router.message(Command("help"))
async def cmd_help(message: Message):
    if message.chat.type in ("group", "supergroup"):
        await message.answer(
            f"{ce('crown')} <b>Admin Commands</b>\n\n"
            f"<b>Giveaway</b>\n"
            f"/ngst — start a new giveaway (message → prize)\n"
            f"/glist — list & manage giveaways\n"
            f"/setmm &lt;number&gt; — set min referrals for participation\n"
            f"/setwin @username — set the winner\n"
            f"/rwin — announce the winner\n\n"
            f"<b>Moderation</b>\n"
            f"/ban · /unban · /kick · /dban · /mute [10m] · /unmute\n"
            f"/warn · /warnings · /resetwarns · /warnlimit\n"
            f"/pin · /unpin · /del · /admins"
        )
    else:
        await message.answer(
            f"{ce('star')} <b>Commands</b>\n\n"
            f"/myref — get your referral links\n"
            f"/help — this message"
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
    ch_info = f"<b>{html.escape(ch.title or '')}</b> (<code>{ch.chat_id}</code>)" if ch else "❌ Not set"
    await message.answer(
        f"{ce('crown')} <b>Owner Panel</b>\n\n"
        f"Users: <b>{u}</b> · Groups: <b>{g}</b>\n"
        f"Active giveaways: <b>{gw}</b> · Participants: <b>{p}</b>\n"
        f"Announcement channel: {ch_info}\n\n"
        f"<b>Setup</b>\n"
        f"/setchannel &lt;@channel|chat_id&gt;\n\n"
        f"<b>Giveaway</b>\n"
        f"/ngst · /glist · /setmm · /setwin · /rwin\n\n"
        f"<b>Welcome/Leave</b>\n"
        f"/setwelcome · /welcome · /resetwelcome · /welcomeon|off\n"
        f"/setleave · /leave · /resetleave · /leaveon|off\n\n"
        f"<b>Force-Join</b>\n"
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
        return await message.answer("Usage: /setchannel <@username|chat_id>")
    try:
        chat = await message.bot.get_chat(args if args.startswith("@") else int(args))
    except Exception as e:
        return await message.answer(f"Error: {e}")
    async with SessionLocal() as s:
        await s.execute(delete(AnnounceChannel))
        s.add(AnnounceChannel(chat_id=chat.id, title=chat.title or str(chat.id)))
        await s.commit()
    await message.answer(
        f"{ce('check')} Announcement channel set: <b>{html.escape(chat.title or str(chat.id))}</b>\n"
        f"Make sure the bot is <b>admin</b> in this channel."
    )

# ─── /ngst — full giveaway flow ────────────────────────────────────────────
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
            "❌ No announcement channel set. Owner must run /setchannel first."
        )
    await state.update_data(group_chat_id=message.chat.id,
                            admin_id=message.from_user.id)
    await state.set_state(GiveawayFlow.waiting_message)
    await message.answer(
        f"{ce('star')} <b>Step 1/2 — Send the giveaway message</b>\n\n"
        f"Send <b>text, photo, or video with caption</b>.\n"
        f"Premium emojis supported {ce('cute')}\n"
        f"Include rules, prize info, dates.\n\n"
        f"I'll post it to <b>{html.escape(ch.title or '')}</b> with a Participate button.\n"
        f"Send /cancel to abort."
    )

@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    cur = await state.get_state()
    if cur in (GiveawayFlow.waiting_message.state, GiveawayFlow.waiting_prize.state):
        await state.clear()
        await message.answer("Cancelled.")

@router.message(GiveawayFlow.waiting_message)
async def save_giveaway_message(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if message.text and message.text.startswith("/"):
        await state.clear()
        return await message.answer("Cancelled.")
    title_src = message.text or message.caption or "Giveaway"
    title = title_src.strip().splitlines()[0][:60] or "Giveaway"
    await state.update_data(msg_chat_id=message.chat.id,
                            msg_id=message.message_id, title=title)
    await state.set_state(GiveawayFlow.waiting_prize)
    await message.answer(
        f"{ce('ring')} <b>Step 2/2 — Send the prize / redeem code</b>\n\n"
        f"How much is the giveaway worth? (e.g. <i>₹500 Amazon voucher</i> or "
        f"<i>Redeem code: XYZ123</i>)\n\n"
        f"Send /cancel to abort."
    )

@router.message(GiveawayFlow.waiting_prize)
async def save_prize(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("group_chat_id"): return
    if message.from_user.id != data.get("admin_id"): return
    if message.text and message.text.startswith("/"):
        await state.clear()
        return await message.answer("Cancelled.")

    prize = (message.text or message.caption or "?").strip()
    await state.clear()

    async with SessionLocal() as s:
        ch = (await s.execute(select(AnnounceChannel))).scalar_one_or_none()
        if not ch:
            return await message.answer("No announcement channel configured.")
        gw = Giveaway(group_chat_id=data["group_chat_id"], title=data["title"],
                      prize=prize, required_referrals=3, is_active=True)
        s.add(gw)
        await s.commit()
        gw_id = gw.id
        announce_id = ch.chat_id
        announce_title = ch.title

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        make_participate_button(gw_id)
    ]])

    try:
        await message.bot.copy_message(
            chat_id=announce_id,
            from_chat_id=data["msg_chat_id"],
            message_id=data["msg_id"],
            reply_markup=kb,
        )
    except Exception as e:
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one()
            gw.is_active = False
            await s.commit()
        return await message.answer(
            f"❌ Could not post to channel: <code>{html.escape(str(e))}</code>\n"
            f"Bot must be admin in <b>{html.escape(announce_title or '')}</b>."
        )

    for mid in (data["msg_id"], message.message_id):
        try: await message.bot.delete_message(data["msg_chat_id"], mid)
        except Exception: pass

    await message.answer(
        f"{ce('check')} Giveaway <b>#{gw_id}</b> announced in "
        f"<b>{html.escape(announce_title or '')}</b>!\n"
        f"{ce('star')} Title: {html.escape(data['title'])}\n"
        f"{ce('ring')} Prize: {html.escape(prize)}\n"
        f"{ce('star')} Min members: <b>3</b> — change with <code>/setmm &lt;number&gt;</code>"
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
        text = f"{ce('crown')} <b>Giveaways</b>\n\n"
        for g in gws:
            status = "🟢 Active" if g.is_active else "🔴 Ended"
            title = html.escape(g.title or "?")
            prize = html.escape((g.prize or "?")[:40])
            winner = f" · 🏆 @{g.winner_username}" if g.winner_username else ""
            text += (f"<b>#{g.id}</b> · {title}\n"
                     f"  {status} · {g.required_referrals} refs · 💰 {prize}{winner}\n\n")
        buttons = []
        for g in gws[:8]:
            buttons.append([InlineKeyboardButton(
                text=f"{'🟢' if g.is_active else '🔴'} #{g.id} · {(g.title or '')[:30]}",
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
            f"🏷 Title: {html.escape(gw.title or '?')}\n"
            f"💰 Prize: {html.escape(gw.prize or '?')}\n"
            f"📊 Status: {'🟢 Active' if gw.is_active else '🔴 Ended'}\n"
            f"👥 Participants: <b>{parts}</b>\n"
            f"🔗 Required referrals: <b>{gw.required_referrals}</b>\n")
    if gw.winner_username: text += f"🏆 Winner: @{gw.winner_username}\n"
    if winners: text += f"🎲 Random winners: {len(winners)}\n"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎲 Random Winner", callback_data=f"glist_random_{gw_id}"),
         InlineKeyboardButton(text="🛑 End", callback_data=f"glist_end_{gw_id}")],
        [InlineKeyboardButton(text="👥 Participants", callback_data=f"glist_parts_{gw_id}"),
         InlineKeyboardButton(text="↩️ Back", callback_data="glist_back")],
    ])
    try: await cb.message.edit_text(text, reply_markup=kb)
    except Exception: await cb.message.answer(text, reply_markup=kb)
    await cb.answer()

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
    await cb.answer("✅ Random winner selected!", show_alert=True)
    await cb.message.answer(
        f"{ce('crown')} <b>Random Winner Selected</b>\n\n"
        f"Giveaway: <b>{html.escape(gtitle or '')}</b> (#{gw_id})\n"
        f"Winner ID: <code>{winner_uid}</code>\n"
        f"Selection: <b>Fair random</b>"
    )
    try:
        await cb.bot.send_message(winner_uid,
            f"{ce('crown')} <b>Congratulations!</b>\n\n"
            f"You won <b>{html.escape(gtitle or '')}</b> {ce('star')}\n"
            f"Contact the group admin to claim.")
    except Exception: pass
    try:
        await cb.bot.send_message(gchat,
            f"{ce('crown')} <b>Winner Selected!</b>\n"
            f"Giveaway: <b>{html.escape(gtitle or '')}</b>\n"
            f"The lucky user has been notified {ce('star')}")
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
    try: await cb.message.edit_text(f"🔴 Giveaway #{gw_id} ended.")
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

# ─── /setwin ───────────────────────────────────────────────────────────────
@router.message(Command("setwin"))
async def cmd_setwin(message: Message, command: CommandObject):
    args = (command.args or "").strip().split()
    if not args:
        return await message.answer(
            "Usage: <code>/setwin @username</code> (in group)\n"
            "or <code>/setwin &lt;giveaway_id&gt; @username</code> (owner, private)")
    is_private = message.chat.type == "private"
    if is_private:
        if message.from_user.id != OWNER_ID:
            return await message.answer(f"{ce('check')} Owner only.")
        if len(args) < 2 or not args[0].isdigit():
            return await message.answer("Private: /setwin <giveaway_id> @username")
        gw_id = int(args[0]); username = args[1].lstrip("@")
        async with SessionLocal() as s:
            gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
            if not gw: return await message.answer("Not found.")
            gw.winner_username = username; await s.commit()
            gtitle = gw.title
        await message.answer(f"{ce('check')} Winner set for <b>#{gw_id}</b> "
                             f"({html.escape(gtitle or '')}):\n🏆 <b>@{html.escape(username)}</b>")
    else:
        if not await is_admin(message) and message.from_user.id != OWNER_ID:
            return await message.answer(f"{ce('check')} Admin only.")
        username = args[0].lstrip("@")
        async with SessionLocal() as s:
            gw = (await s.execute(
                select(Giveaway).where(Giveaway.group_chat_id == message.chat.id)
                .order_by(Giveaway.id.desc()).limit(1)
            )).scalar_one_or_none()
            if not gw: return await message.answer("No giveaway for this group. Run /ngst first.")
            gw.winner_username = username; await s.commit()
            gw_id = gw.id
        await message.answer(f"{ce('check')} Winner set for <b>#{gw_id}</b>:\n"
                             f"🏆 <b>@{html.escape(username)}</b>\n\nUse /rwin to announce.")

# ─── /rwin — announce winner ───────────────────────────────────────────────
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
                Giveaway.id == int(args[0]), Giveaway.group_chat_id == message.chat.id
            ))).scalar_one_or_none()
        else:
            gw = (await s.execute(select(Giveaway).where(
                Giveaway.group_chat_id == message.chat.id,
                Giveaway.winner_username != None,
            ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()
        if not gw or not gw.winner_username:
            return await message.answer(f"{ce('check')} No winner set. Use /setwin @username first.")
        username = gw.winner_username
        title = gw.title or "Giveaway"
        prize = gw.prize or "Reward"
        gw_id = gw.id

    fancy_win = fancy("WINNER WINNER")
    text = (
        f"✨🏆 <b>{fancy_win}</b> 🏆✨\n\n"
        f"🎉 <b>Congratulations</b> @{html.escape(username)}!\n\n"
        f"🏆 Giveaway: <b>{html.escape(title)}</b> (#{gw_id})\n"
        f"💰 Prize: <b>{html.escape(prize)}</b>\n\n"
        f"📞 Contact admin to claim your reward!\n"
        f"{ce('heart')} Thanks to everyone who participated."
    )
    await message.answer(text)

# ─── /setmm — minimum referrals for participation ─────────────────────────
@router.message(Command("setmm"))
async def cmd_setmm(message: Message, command: CommandObject):
    """Admin sets how many new members a user must invite to participate."""
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Use /setmm in a group.")
    if not await is_admin(message) and message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Admin only.")

    args = (command.args or "").strip().split()
    if not args:
        return await message.answer(
            f"{ce('star')} <b>Set Minimum Members</b>\n\n"
            f"<code>/setmm &lt;number&gt;</code> — latest active giveaway ke liye\n"
            f"<code>/setmm &lt;giveaway_id&gt; &lt;number&gt;</code> — specific giveaway ke liye\n\n"
            f"Example: <code>/setmm 5</code> → user ko 5 naye members invite karne honge.\n"
            f"<code>/setmm 0</code> → koi bhi participate kar sakta hai (no referrals)."
        )

    try:
        if len(args) >= 2 and args[0].isdigit():
            gw_id = int(args[0])
            new_count = int(args[1])
        else:
            gw_id = None
            new_count = int(args[0])
    except ValueError:
        return await message.answer("❌ Number numeric hona chahiye.")

    if new_count < 0:
        return await message.answer("❌ 0 ya usse zyada hona chahiye.")

    async with SessionLocal() as s:
        if gw_id is not None:
            gw = (await s.execute(select(Giveaway).where(
                Giveaway.id == gw_id,
                Giveaway.group_chat_id == message.chat.id,
            ))).scalar_one_or_none()
        else:
            gw = (await s.execute(select(Giveaway).where(
                Giveaway.group_chat_id == message.chat.id,
                Giveaway.is_active == True,
            ).order_by(Giveaway.id.desc()).limit(1))).scalar_one_or_none()

        if not gw:
            return await message.answer(
                f"{ce('check')} No active giveaway in this group.\n"
                f"Start one with /ngst first."
            )

        old_count = gw.required_referrals
        gw.required_referrals = new_count
        await s.commit()
        gw_id_final = gw.id
        gw_title = gw.title

    if new_count == 0:
        extra = f"{ce('star')} Now <b>anyone</b> can participate (no referrals needed)."
    else:
        extra = (f"{ce('star')} Users must invite <b>{new_count} new members</b> "
                 f"to participate.")

    await message.answer(
        f"{ce('check')} <b>Minimum members updated</b>\n\n"
        f"🏷 Giveaway: <b>#{gw_id_final}</b> · {html.escape(gw_title or '')}\n"
        f"👥 Required: <b>{old_count}</b> → <b>{new_count}</b>\n\n{extra}"
    )

# ─── Welcome / Leave commands ──────────────────────────────────────────────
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

# ─── Force Join ────────────────────────────────────────────────────────────
@router.message(Command("addforcejoin"))
async def add_fj(message: Message, command: CommandObject):
    if message.from_user.id != OWNER_ID:
        return await message.answer(f"{ce('check')} Owner only.")
    args = (command.args or "").strip()
    if not args: return await message.answer("Usage: /addforcejoin <@username|chat_id>")
    try:
        chat = await message.bot.get_chat(args if args.startswith("@") else int(args))
    except Exception as e:
        return await message.answer(f"Error: {e}")
    async with SessionLocal() as s:
        exists = (await s.execute(
            select(ForceJoinChannel).where(ForceJoinChannel.chat_id == chat.id)
        )).scalar_one_or_none()
        if exists: return await message.answer("Already added.")
        s.add(ForceJoinChannel(chat_id=chat.id, title=chat.title or str(chat.id),
                               username=chat.username and f"@{chat.username}"))
        await s.commit()
    await message.answer(f"{ce('check')} Added <b>{html.escape(chat.title or '')}</b>.")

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
    await message.answer(f"{ce('check')} Force-join {'enabled' if on else 'disabled'} for {chat_id}.")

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
            tpl = grp.welcome_text or DEFAULT_WELCOME
            try: cnt = await event.bot.get_chat_member_count(event.chat.id)
            except Exception: cnt = 0
            try:
                await event.bot.send_message(event.chat.id,
                    render_template(tpl, member=user, chat=event.chat, count=cnt))
            except Exception: pass
        elif left and grp.leave_on:
            tpl = grp.leave_text or DEFAULT_LEAVE
            try: cnt = await event.bot.get_chat_member_count(event.chat.id)
            except Exception: cnt = 0
            try:
                await event.bot.send_message(event.chat.id,
                    render_template(tpl, member=user, chat=event.chat, count=cnt))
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
    await message.answer(f"{ce('check')} <b>Banned</b>\n👤 {t.mention_html()}\n"
                         f"🛡 {message.from_user.mention_html()}\n📝 {r or '—'}")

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
    text = f"{ce('crown')} <b>Admins</b>\n\n"
    for a in admins:
        role = "👑" if a.status == ChatMemberStatus.CREATOR else "🛡"
        text += f"{role} {a.user.mention_html()}\n"
    await message.reply(text)

# ─── Referral links ────────────────────────────────────────────────────────
@router.message(Command("myref"))
async def my_ref_list(message: Message):
    if message.chat.type != "private":
        return await message.answer("Use /myref in private chat.")
    async with SessionLocal() as s:
        giveaways = (await s.execute(
            select(Giveaway).where(Giveaway.is_active == True).order_by(Giveaway.id.desc()).limit(10)
        )).scalars().all()
    if not giveaways:
        return await message.answer("No active giveaways right now.")
    me = await message.bot.get_me()
    text = f"{ce('star')} <b>Your referral links</b>\n\n"
    for g in giveaways:
        link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}_{g.id}"
        text += (f"<b>#{g.id} {html.escape(g.title or '')}</b> "
                 f"({g.required_referrals} refs)\n<code>{link}</code>\n\n")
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
        f"Referrals: <b>{refs}</b> / {gw.required_referrals}"
    )

# ─── Participate callback ──────────────────────────────────────────────────
@router.callback_query(F.data.startswith("gw_enter_"))
async def gw_enter(cb: CallbackQuery):
    gw_id = int(cb.data.split("_")[-1])
    uid = cb.from_user.id
    async with SessionLocal() as s:
        gw = (await s.execute(select(Giveaway).where(Giveaway.id == gw_id))).scalar_one_or_none()
        if not gw or not gw.is_active:
            return await cb.answer("Giveaway ended.", show_alert=True)

        existing = (await s.execute(select(Participant).where(
            Participant.giveaway_id == gw_id, Participant.user_id == uid
        ))).scalar_one_or_none()
        if existing:
            return await cb.answer("✅ You're already entered!", show_alert=True)

        fj = (await s.execute(select(GroupForceJoin).where(
            GroupForceJoin.group_chat_id == gw.group_chat_id
        ))).scalars().all()
        for r in fj:
            if not await user_in_channel(cb.bot, r.channel_chat_id, uid):
                return await cb.answer(
                    f"❌ Join @{r.channel_username or r.channel_chat_id} first!",
                    show_alert=True,
                )

        refs = (await s.execute(select(func.count(Referral.id)).where(
            Referral.giveaway_id == gw_id, Referral.referrer_id == uid
        ))).scalar() or 0
        if refs < gw.required_referrals:
            me = await cb.bot.get_me()
            link = f"https://t.me/{me.username}?start=ref_{uid}_{gw_id}"
            return await cb.answer(
                f"❌ Need {gw.required_referrals} referrals\n"
                f"You have: {refs}\n\n"
                f"Your link:\n{link}",
                show_alert=True,
            )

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
# MAIN — web server FIRST (fast port bind), bot polling SECOND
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

    # ─── 1. Start uvicorn FIRST so Render sees an open port quickly ────────
    config = uvicorn.Config(
        web,
        host="0.0.0.0",
        port=WEB_PORT,
        log_level="info",
        access_log=False,
        loop="asyncio",
    )
    server = uvicorn.Server(config)
    server_task = asyncio.create_task(server.serve(), name="uvicorn")

    # Wait up to 10s for uvicorn to bind
    for _ in range(100):
        await asyncio.sleep(0.1)
        if getattr(server, "started", False):
            print(f"✅ Web server listening on 0.0.0.0:{WEB_PORT}", flush=True)
            break
    else:
        print("⚠️  Uvicorn did not report started within 10s", flush=True)

    # ─── 2. Init database ─────────────────────────────────────────────────
    try:
        await init_db()
        print("✅ Database ready", flush=True)
    except Exception as e:
        print(f"❌ DB init failed: {e}", flush=True)
        server_task.cancel()
        raise SystemExit(1)

    # ─── 3. Verify bot token ──────────────────────────────────────────────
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

    # ─── 4. Start polling ─────────────────────────────────────────────────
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
