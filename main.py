"""HaRo Guard - single-file backend (FastAPI + Aiogram 3). Run: python main.py"""
import asyncio, hashlib, hmac, html, ipaddress, json, logging, os, re, secrets, socket, sqlite3, threading, time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import aiohttp, uvicorn
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.filters import Command, CommandStart
from aiogram.types import (BotCommand, BotCommandScopeAllChatAdministrators, BotCommandScopeDefault,
                           ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup)
from cryptography.fernet import Fernet
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

HERE = Path(__file__).parent
if (HERE / ".env").exists():  # tiny .env loader (no extra dependency)
    for ln in (HERE / ".env").read_text().splitlines():
        if "=" in ln and not ln.lstrip().startswith("#"):
            k, v = ln.split("=", 1); os.environ.setdefault(k.strip(), v.strip())
E = os.environ
if not E.get("ENCRYPTION_KEY"):
    raise SystemExit('Set ENCRYPTION_KEY. Generate: python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"')
FERNET = Fernet(E["ENCRYPTION_KEY"].encode())
SECURE = E.get("INSECURE_DEV") != "1"  # Secure cookies need HTTPS; set INSECURE_DEV=1 only for local http
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
esc = html.escape

# ------------------------------------------------------------------ database
_c = sqlite3.connect(E.get("DB_PATH", "haroguard.db"), check_same_thread=False, isolation_level=None)
_c.row_factory = sqlite3.Row
_c.execute("PRAGMA journal_mode=WAL")
_l = threading.Lock()
_c.executescript("""
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS bots(id INTEGER PRIMARY KEY AUTOINCREMENT, tg_id INTEGER UNIQUE, label TEXT, username TEXT,
  token_enc TEXT, enabled INTEGER DEFAULT 1, added INTEGER);
CREATE TABLE IF NOT EXISTS groups(bot_id INTEGER, chat_id INTEGER, title TEXT, rules TEXT, welcome TEXT,
  ai_on INTEGER DEFAULT 0, ai_paused INTEGER DEFAULT 0, ai_cd INTEGER DEFAULT 20, warn_limit INTEGER DEFAULT 3,
  PRIMARY KEY(bot_id, chat_id));
CREATE TABLE IF NOT EXISTS warns(bot_id INTEGER, chat_id INTEGER, user_id INTEGER, reason TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS filters(bot_id INTEGER, chat_id INTEGER, kw TEXT, reply TEXT, PRIMARY KEY(bot_id, chat_id, kw));
CREATE TABLE IF NOT EXISTS ai_usage(ts INTEGER, bot_id INTEGER, chat_id INTEGER, tokens INTEGER);
CREATE TABLE IF NOT EXISTS logs(ts INTEGER, bot_id INTEGER, msg TEXT);
""")

def q(sql, a=(), one=False, last=False):
    with _l:
        cur = _c.execute(sql, a)
        return cur.lastrowid if last else (cur.fetchone() if one else cur.fetchall())

def kget(k, d=None):
    r = q("SELECT v FROM kv WHERE k=?", (k,), one=True); return r["v"] if r else d
def kset(k, v): q("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
def alog(bid, msg):  # audit/activity log; never pass secrets here
    logging.info("[bot %s] %s", bid, msg); q("INSERT INTO logs VALUES(?,?,?)", (int(time.time()), bid, msg[:400]))

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + "$" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()
def verify_pw(pw):
    try: s, h = kget("owner_hash", "").split("$")
    except ValueError: return False
    return hmac.compare_digest(hash_pw(pw, bytes.fromhex(s)).split("$")[1], h)

# ------------------------------------------------------------------------ AI
def ai_cfg(): return json.loads(kget("ai", "{}"))

def safe_url(u):  # SSRF guard: HTTPS only, no private/loopback/link-local/metadata addresses
    p = urlparse(u)
    if p.scheme != "https" or not p.hostname: raise ValueError("API Base URL must be HTTPS")
    for i in socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(i[4][0]).is_global: raise ValueError("Private or reserved address blocked")

async def ai_chat(messages, cfg=None):
    cfg = cfg or ai_cfg()
    if not cfg.get("key"): raise RuntimeError("AI provider not configured")
    base = cfg["base_url"].rstrip("/"); await asyncio.to_thread(safe_url, base)
    body = {"model": cfg["model"], "temperature": float(cfg.get("temp", 0.7)), "max_tokens": int(cfg.get("max_tokens", 300)),
            "messages": [{"role": "system", "content": cfg.get("system") or "Reply briefly in the user's language (English or Hinglish)."}] + messages}
    hdr = {"Authorization": "Bearer " + FERNET.decrypt(cfg["key"].encode()).decode()}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=float(cfg.get("timeout", 20)))) as s:
        async with s.post(base + "/chat/completions", json=body, headers=hdr, allow_redirects=False) as r:
            d = await r.json(content_type=None)
            if r.status != 200: raise RuntimeError(f"Provider error {r.status}: {str((d.get('error') or {}).get('message', ''))[:120]}")
    return d["choices"][0]["message"]["content"].strip(), int((d.get("usage") or {}).get("total_tokens", 0))

# ------------------------------------------------------------- telegram bot
T = {"en": {"start": "Welcome to HaRo Guard!\n\nYour smart Telegram group assistant.",
            "help": "/rules /id /userinfo /admins /warnings /report /ping\nAdmins: /ban /unban /kick /mute [10m] /unmute /warn /resetwarn /pin /unpin /purge /lock /unlock /promote /demote /setrules /setwelcome /filter /unfilter /aipause /airesume",
            "rules": "Be respectful. No spam. No abuse. Follow the admins.", "about": "HaRo Guard - group management with optional AI replies."},
     "hi": {"start": "HaRo Guard me aapka swagat hai!\n\nAapka smart Telegram group assistant.",
            "help": "/rules /id /userinfo /admins /warnings /report /ping\nAdmins: /ban /unban /kick /mute [10m] /unmute /warn /resetwarn /pin /unpin /purge /lock /unlock /promote /demote /setrules /setwelcome /filter /unfilter /aipause /airesume",
            "rules": "Sabka respect karein. Spam nahi. Gaali nahi. Admins ki baat maanein.", "about": "HaRo Guard - group management aur optional AI replies."}}
MEMBER = [("start", "About the bot"), ("help", "Show commands"), ("rules", "Group rules"), ("id", "Show IDs"), ("userinfo", "User info"),
          ("admins", "List admins"), ("warnings", "Check warnings"), ("report", "Report a message"), ("ping", "Check the bot")]
ADMINC = MEMBER + [(c, d) for c, d in [("ban", "Ban (reply)"), ("unban", "Unban"), ("kick", "Kick (reply)"), ("mute", "Mute (reply)"), ("unmute", "Unmute"),
          ("warn", "Warn (reply)"), ("resetwarn", "Clear warnings"), ("pin", "Pin (reply)"), ("unpin", "Unpin"), ("purge", "Delete up to reply"),
          ("lock", "Lock chat"), ("unlock", "Unlock chat"), ("promote", "Promote"), ("demote", "Demote"), ("setrules", "Set rules"),
          ("setwelcome", "Set welcome"), ("filter", "Add filter"), ("unfilter", "Remove filter"), ("aipause", "Pause AI"), ("airesume", "Resume AI")]]
ADM = {c for c, _ in ADMINC[len(MEMBER):]}
DUR = re.compile(r"^(\d+)([mhdw])$")
FULL = ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True, can_send_videos=True,
                       can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True)

def grp(bid, cid, title=None):
    q("INSERT OR IGNORE INTO groups(bot_id,chat_id,title) VALUES(?,?,?)", (bid, cid, title))
    if title: q("UPDATE groups SET title=? WHERE bot_id=? AND chat_id=?", (title, bid, cid))
    return q("SELECT * FROM groups WHERE bot_id=? AND chat_id=?", (bid, cid), one=True)

async def is_adm(m, uid=None, strict=True):
    try:
        if uid is None:
            if m.sender_chat and m.sender_chat.id == m.chat.id: return True  # anonymous admin
            uid = m.from_user.id
        mem = await m.bot.get_chat_member(m.chat.id, uid)
    except (TelegramAPIError, AttributeError): return False
    if mem.status == "creator": return True
    return mem.status == "administrator" and (not strict or bool(getattr(mem, "can_restrict_members", False)))

def make_dp(bid):
    r, dp = Router(), Dispatcher(); dp.include_router(r)
    GR = F.chat.type.in_({"group", "supergroup"})
    seen, last_u, last_g, minute, ctx = deque(maxlen=1000), {}, {}, defaultdict(list), defaultdict(lambda: deque(maxlen=8))
    lang = lambda uid: kget(f"lang:{bid}:{uid}", "en")
    kb = lambda l: InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Help", callback_data="u:help"), InlineKeyboardButton(text="Rules", callback_data="u:rules")],
                                                         [InlineKeyboardButton(text="Language", callback_data="u:lang"), InlineKeyboardButton(text="About", callback_data="u:about")]])

    @r.message(CommandStart(), F.chat.type == "private")
    async def start(m): await m.answer(T[lang(m.from_user.id)]["start"], reply_markup=kb(lang(m.from_user.id)))

    @r.callback_query(F.data.startswith("u:"))
    async def cb(c):
        k = c.data[2:]
        if k in ("en", "hi"): kset(f"lang:{bid}:{c.from_user.id}", k); k = "start"
        l = lang(c.from_user.id)
        mk = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="English", callback_data="u:en"), InlineKeyboardButton(text="Hinglish", callback_data="u:hi")]]) if k == "lang" else kb(l)
        await c.message.edit_text("🌐 Choose language" if k == "lang" else T[l].get(k, T[l]["start"]), reply_markup=mk); await c.answer()

    @r.message(Command("help", "rules", "id", "userinfo", "admins", "warnings", "report", "ping", "start"))
    async def member_cmd(m, command):
        c, l = command.command, lang(m.from_user.id); rp = m.reply_to_message
        u = rp.from_user if rp and rp.from_user else m.from_user
        if c in ("start", "help"): return await m.answer(T[l]["help"] if c == "help" else T[l]["start"])
        if c == "ping": return await m.answer("🏓 Pong!")
        if c == "id": return await m.answer(f"👤 <code>{u.id}</code>\n👥 <code>{m.chat.id}</code>")
        if c == "userinfo": return await m.answer(f"👤 {esc(u.full_name)}\n🆔 <code>{u.id}</code>\n@{esc(u.username or '-')}\n🤖 bot: {u.is_bot}")
        if m.chat.type == "private": return await m.answer("ℹ️ Use this in a group.")
        g = grp(bid, m.chat.id, m.chat.title)
        if c == "rules": return await m.answer("📜 " + (esc(g["rules"]) if g["rules"] else T[l]["rules"]))
        if c == "admins":
            a = [x for x in await m.bot.get_chat_administrators(m.chat.id) if not x.user.is_bot]
            return await m.answer("👮 " + "\n".join(("👑 " if x.status == "creator" else "🛡 ") + esc(x.user.full_name) for x in a))
        if c == "warnings":
            n = q("SELECT COUNT(*) n FROM warns WHERE bot_id=? AND chat_id=? AND user_id=?", (bid, m.chat.id, u.id), one=True)["n"]
            return await m.answer(f"📊 {esc(u.full_name)}: <b>{n}/{g['warn_limit']}</b>")
        if c == "report":
            if not rp: return await m.reply("↩️ Reply to the message you want to report.")
            ids = [x.user.id for x in await m.bot.get_chat_administrators(m.chat.id) if not x.user.is_bot]
            return await m.reply("🚨 Reported to admins. " + "".join(f'<a href="tg://user?id={i}">\u2063</a>' for i in ids))

    @r.message(Command(*ADM), GR)
    async def admin_cmd(m, command):
        c, arg, rp = command.command, (command.args or "").strip(), m.reply_to_message
        if not await is_adm(m): return await m.reply("⛔ Only admins with the Ban users permission can do this.")
        g, cid = grp(bid, m.chat.id, m.chat.title), m.chat.id
        t = rp.from_user if rp and rp.from_user and not rp.forum_topic_created else None
        try:
            if c == "setrules" or c == "setwelcome":
                if not arg: return await m.reply("ℹ️ Usage: /" + c + " text" + (" ({name} = member)" if c == "setwelcome" else ""))
                q(f"UPDATE groups SET {'rules' if c == 'setrules' else 'welcome'}=? WHERE bot_id=? AND chat_id=?", (arg[:1500], bid, cid)); return await m.reply("✅ Saved.")
            if c in ("aipause", "airesume"):
                q("UPDATE groups SET ai_paused=? WHERE bot_id=? AND chat_id=?", (int(c == "aipause"), bid, cid)); return await m.reply("⏸ AI paused." if c == "aipause" else "▶️ AI resumed (works only if the owner enabled AI for this group).")
            if c == "filter":
                kw, _, rep = arg.partition(" ")
                if not rep: return await m.reply("ℹ️ Usage: /filter keyword reply text")
                q("INSERT OR REPLACE INTO filters VALUES(?,?,?,?)", (bid, cid, kw.lower(), rep[:1000])); return await m.reply("✅ Filter added.")
            if c == "unfilter": q("DELETE FROM filters WHERE bot_id=? AND chat_id=? AND kw=?", (bid, cid, arg.lower())); return await m.reply("✅ Filter removed.")
            if c == "lock" or c == "unlock":
                await m.bot.set_chat_permissions(cid, ChatPermissions(can_send_messages=False) if c == "lock" else FULL); return await m.reply("🔒 Locked." if c == "lock" else "🔓 Unlocked.")
            if c in ("pin", "unpin"):
                if c == "pin" and not rp: return await m.reply("↩️ Reply to a message.")
                await (m.bot.pin_chat_message(cid, rp.message_id) if c == "pin" else m.bot.unpin_chat_message(cid, rp.message_id if rp else None)); return await m.reply("📌 Done.")
            if c == "purge":
                if not rp: return await m.reply("↩️ Reply to the first message to delete.")
                ids = list(range(rp.message_id, m.message_id + 1))[-1000:]
                for i in range(0, len(ids), 100): await m.bot.delete_messages(cid, ids[i:i + 100])
                return
            uid = t.id if t else (int(arg) if c == "unban" and arg.isdigit() else None)
            if not uid: return await m.reply("↩️ Reply to a member's message with this command.")
            if uid == m.bot.id: return await m.reply("🤖 Not on myself.")
            if c in ("ban", "kick", "mute", "warn", "promote", "demote") and await is_adm(m, uid, strict=False): return await m.reply("🛡 I can't do that to an admin.")
            who = f'<a href="tg://user?id={uid}">{esc(t.full_name) if t else uid}</a>'
            if c == "ban": await m.bot.ban_chat_member(cid, uid); out = "🔨 banned"
            elif c == "unban": await m.bot.unban_chat_member(cid, uid, only_if_banned=True); out = "✅ unbanned"
            elif c == "kick": await m.bot.ban_chat_member(cid, uid); await m.bot.unban_chat_member(cid, uid, only_if_banned=True); out = "👢 removed"
            elif c == "mute":
                d = DUR.match(arg.split(" ")[0]) if arg else None
                until = datetime.now(timezone.utc) + timedelta(seconds=int(d[1]) * {"m": 60, "h": 3600, "d": 86400, "w": 604800}[d[2]]) if d else None
                await m.bot.restrict_chat_member(cid, uid, permissions=ChatPermissions(can_send_messages=False), until_date=until); out = "🔇 muted" + (f" for {d[0]}" if d else "")
            elif c == "unmute": await m.bot.restrict_chat_member(cid, uid, permissions=(await m.bot.get_chat(cid)).permissions or FULL); out = "🔊 unmuted"
            elif c == "promote": await m.bot.promote_chat_member(cid, uid, can_delete_messages=True, can_restrict_members=True, can_pin_messages=True, can_invite_users=True); out = "⬆️ promoted"
            elif c == "demote": await m.bot.promote_chat_member(cid, uid, can_delete_messages=False, can_restrict_members=False, can_pin_messages=False, can_invite_users=False); out = "⬇️ demoted"
            elif c == "resetwarn": q("DELETE FROM warns WHERE bot_id=? AND chat_id=? AND user_id=?", (bid, cid, uid)); out = "♻️ warnings cleared"
            elif c == "warn":
                q("INSERT INTO warns VALUES(?,?,?,?,?)", (bid, cid, uid, arg[:200], int(time.time())))
                n = q("SELECT COUNT(*) n FROM warns WHERE bot_id=? AND chat_id=? AND user_id=?", (bid, cid, uid), one=True)["n"]
                out = f"⚠️ warned ({n}/{g['warn_limit']})"
                if n >= g["warn_limit"]:
                    await m.bot.restrict_chat_member(cid, uid, permissions=ChatPermissions(can_send_messages=False), until_date=datetime.now(timezone.utc) + timedelta(days=1))
                    q("DELETE FROM warns WHERE bot_id=? AND chat_id=? AND user_id=?", (bid, cid, uid)); out += " - limit reached, muted 24h"
            alog(bid, f"{c} chat={cid} by={m.from_user.id} target={uid}")
            await m.reply(f"{who} {out}")
        except TelegramAPIError as e: await m.reply("❌ " + esc(e.message))

    @r.message(GR, F.new_chat_members)
    async def joined(m):
        g = grp(bid, m.chat.id, m.chat.title); hum = [u for u in m.new_chat_members if not u.is_bot]
        if hum: await m.answer((esc(g["welcome"]) if g["welcome"] else "Welcome {name}! 👋\n\nPlease follow the group rules.\n\nPowered by HaRo Guard.").replace("{name}", ", ".join(f'<a href="tg://user?id={u.id}">{esc(u.full_name)}</a>' for u in hum)))

    @r.message(GR, F.text, ~F.text.startswith("/"))
    async def text(m):
        if not m.from_user or m.from_user.is_bot or m.sender_chat: return  # ignore bots -> no reply loops
        g, low, cid, uid = grp(bid, m.chat.id, m.chat.title), m.text.lower(), m.chat.id, m.from_user.id
        for f in q("SELECT kw,reply FROM filters WHERE bot_id=? AND chat_id=?", (bid, cid)):
            if f["kw"] in low: return await m.reply(f["reply"], parse_mode=None)
        cfg = ai_cfg()
        if not (g["ai_on"] and not g["ai_paused"] and cfg.get("on") and cfg.get("key")) or len(m.text) > 1000: return
        if (cid, m.message_id) in seen: return
        seen.append((cid, m.message_id)); now = time.time()
        if any(x.strip() and x.strip() in low for x in cfg.get("exclude_kw", "").lower().split(",")): return
        if str(uid) in [x.strip() for x in cfg.get("exclude_users", "").split(",")]: return
        minute[cid] = [x for x in minute[cid] if now - x < 60]
        if now - last_u.get((cid, uid), 0) < g["ai_cd"] or now - last_g.get(cid, 0) < 2 or len(minute[cid]) >= 10: return
        day0 = int(datetime.now().replace(hour=0, minute=0, second=0).timestamp())
        if cfg.get("daily_tokens") and q("SELECT COALESCE(SUM(tokens),0) s FROM ai_usage WHERE ts>?", (day0,), one=True)["s"] >= int(cfg["daily_tokens"]): return
        last_u[(cid, uid)] = last_g[cid] = now; minute[cid].append(now)
        c = ctx[cid]; c.append({"role": "user", "content": f"{m.from_user.first_name}: {m.text}"})
        try:
            ans, tok = await ai_chat(list(c) if cfg.get("context") else [c[-1]], cfg)
            c.append({"role": "assistant", "content": ans}); q("INSERT INTO ai_usage VALUES(?,?,?,?)", (int(now), bid, cid, tok))
            await m.reply(ans[:4000], parse_mode=None)
        except Exception as e: alog(bid, f"AI reply failed: {type(e).__name__}")
    return dp

# ----------------------------------------------------------- worker manager
W, LOCK = {}, asyncio.Lock()
async def start_bot(bid):
    async with LOCK:  # one polling task per bot in this process
        w = W.get(bid)
        if w and w["task"] and not w["task"].done(): return
        W[bid] = w = {"status": "connecting", "hb": 0, "started": 0, "err": "", "task": None}
        w["task"] = asyncio.create_task(run_bot(bid, w))

async def stop_bot(bid):
    w = W.get(bid)
    if w and w["task"] and not w["task"].done():
        w["task"].cancel(); await asyncio.gather(w["task"], return_exceptions=True)
    if w: w.update(status="stopped", started=0)

async def heartbeat(bot, w):
    while True:
        await asyncio.sleep(15)
        try: await bot.get_me(); w["hb"] = time.time(); w["status"] = "running"
        except Exception as e: w["status"], w["err"] = "error", type(e).__name__

async def run_bot(bid, w):
    delay = 5
    while True:
        bot = None
        try:
            tok = FERNET.decrypt(q("SELECT token_enc FROM bots WHERE id=?", (bid,), one=True)["token_enc"].encode()).decode()
            bot = Bot(tok, default=DefaultBotProperties(parse_mode="HTML")); await bot.get_me(); w.update(status="connected", err="")
            await bot.delete_webhook(drop_pending_updates=False)
            await bot.set_my_commands([BotCommand(command=a, description=b) for a, b in MEMBER], scope=BotCommandScopeDefault())
            await bot.set_my_commands([BotCommand(command=a, description=b) for a, b in ADMINC], scope=BotCommandScopeAllChatAdministrators())
            w.update(status="running", started=time.time(), hb=time.time()); alog(bid, "Worker running")
            hb = asyncio.create_task(heartbeat(bot, w))
            try: await make_dp(bid).start_polling(bot, handle_signals=False, allowed_updates=["message", "callback_query"])
            finally: hb.cancel()
            delay = 5
        except asyncio.CancelledError: raise
        except TelegramUnauthorizedError: w.update(status="error", err="Token revoked or invalid", started=0); alog(bid, "Token rejected by Telegram; worker stopped"); return
        except Exception as e: w.update(status="error", err=type(e).__name__, started=0); alog(bid, f"Worker crashed ({type(e).__name__}); retry in {delay}s")
        finally:
            if bot: await bot.session.close()
        await asyncio.sleep(delay); delay = min(delay * 2, 120)

# ------------------------------------------------------------------ website
@asynccontextmanager
async def lifespan(app):
    if not kget("owner_hash"):
        if len(E.get("OWNER_PASSWORD", "")) < 10: raise SystemExit("Set OWNER_PASSWORD (10+ chars) for the first start.")
        kset("owner_hash", await asyncio.to_thread(hash_pw, E["OWNER_PASSWORD"])); alog(0, "Owner account created")
    for b in q("SELECT id FROM bots WHERE enabled=1"): await start_bot(b["id"])  # startup recovery
    yield
    for bid in list(W): await stop_bot(bid)

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
SESS, ATT = {}, defaultdict(list)

@app.middleware("http")
async def headers(req, nxt):
    r = await nxt(req)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                      "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'"})
    return r

def sess(req, write=False):
    s, now = SESS.get(req.cookies.get("sid", "")), time.time()
    if not s or s["exp"] < now or s["max"] < now: raise HTTPException(401, "Login required")
    if write and not hmac.compare_digest(req.headers.get("x-csrf", ""), s["csrf"]): raise HTTPException(403, "CSRF check failed")
    s["exp"] = now + 1800; return s

@app.get("/", response_class=HTMLResponse)
async def index(): return (HERE / "index.html").read_text(encoding="utf-8")

def running(): return any(w["status"] == "running" and time.time() - w["hb"] < 60 for w in W.values())
@app.get("/health")
async def health(): return {"ok": True, "bots_running": sum(w["status"] == "running" for w in W.values())}
@app.get("/status", response_class=HTMLResponse)
async def status():
    t = "Bot is running" if running() else "Bot is not running"
    return f'<!doctype html><meta name=viewport content="width=device-width,initial-scale=1"><title>Status</title><body style="margin:0;background:#000;color:#10b981;font:600 22px system-ui;display:grid;place-items:center;height:100vh">{t}'

@app.post("/api/login")
async def login(req: Request, res: Response):
    ip, now = req.client.host if req.client else "?", time.time()
    ATT[ip] = [x for x in ATT[ip] if now - x < 300]
    if len(ATT[ip]) >= 5: raise HTTPException(429, "Too many attempts. Wait a few minutes.")
    if not await asyncio.to_thread(verify_pw, str((await req.json()).get("password", ""))):
        ATT[ip].append(now); alog(0, f"Failed login from {ip}"); raise HTTPException(401, "Wrong password")
    sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    SESS[sid] = {"csrf": csrf, "exp": now + 1800, "max": now + 43200}
    res.set_cookie("sid", sid, httponly=True, secure=SECURE, samesite="strict", max_age=43200); alog(0, f"Owner login from {ip}")
    return {"csrf": csrf}

@app.get("/api/me")
async def me(req: Request): return {"csrf": sess(req)["csrf"]}
@app.post("/api/logout")
async def logout(req: Request, res: Response): sess(req, True); SESS.pop(req.cookies.get("sid", ""), None); res.delete_cookie("sid"); return {"ok": True}

@app.post("/api/password")
async def password(req: Request):
    sess(req, True); d = await req.json(); new = str(d.get("new", ""))
    if len(new) < 10: raise HTTPException(400, "New password needs 10+ characters")
    if not await asyncio.to_thread(verify_pw, str(d.get("old", ""))): raise HTTPException(401, "Current password is wrong")
    kset("owner_hash", await asyncio.to_thread(hash_pw, new)); keep = req.cookies.get("sid")
    for k in [k for k in SESS if k != keep]: del SESS[k]
    alog(0, "Owner password changed"); return {"ok": True}

def bot_view(r):
    w, now = W.get(r["id"], {}), time.time()
    return {"id": r["id"], "tg_id": r["tg_id"], "label": r["label"], "username": r["username"], "status": w.get("status", "stopped"), "error": w.get("err", ""),
            "uptime": int(now - w["started"]) if w.get("started") else 0, "heartbeat": int(now - w["hb"]) if w.get("hb") else None,
            "groups": [dict(x) for x in q("SELECT chat_id,title,ai_on,ai_paused,ai_cd FROM groups WHERE bot_id=?", (r["id"],))]}

@app.get("/api/bots")
async def bots(req: Request): sess(req); return [bot_view(r) for r in q("SELECT * FROM bots ORDER BY id")]

@app.post("/api/bots")
async def add_bot(req: Request):
    sess(req, True); d = await req.json(); token = str(d.get("token", "")).strip()
    if not re.fullmatch(r"\d{5,}:[\w-]{30,}", token): raise HTTPException(400, "Token format is invalid")
    b = Bot(token)
    try: me_ = await b.get_me()
    except TelegramAPIError: raise HTTPException(400, "Telegram rejected this token")
    finally: await b.session.close()
    if q("SELECT 1 FROM bots WHERE tg_id=?", (me_.id,), one=True): raise HTTPException(409, "This bot is already registered")
    bid = q("INSERT INTO bots(tg_id,label,username,token_enc,added) VALUES(?,?,?,?,?)",
            (me_.id, str(d.get("label", "")).strip()[:40] or me_.full_name, me_.username, FERNET.encrypt(token.encode()).decode(), int(time.time())), last=True)
    alog(bid, f"Bot @{me_.username} registered"); await start_bot(bid)
    return bot_view(q("SELECT * FROM bots WHERE id=?", (bid,), one=True))

@app.post("/api/bots/{bid}/{action}")
async def bot_action(bid: int, action: str, req: Request):
    sess(req, True)
    if not q("SELECT 1 FROM bots WHERE id=?", (bid,), one=True): raise HTTPException(404, "Bot not found")
    if action not in ("start", "stop", "restart"): raise HTTPException(400, "Unknown action")
    if action != "start": await stop_bot(bid)
    if action != "stop": await start_bot(bid)
    q("UPDATE bots SET enabled=? WHERE id=?", (int(action != "stop"), bid)); alog(bid, f"Owner action: {action}"); return {"ok": True}

@app.delete("/api/bots/{bid}")
async def remove_bot(bid: int, req: Request):
    sess(req, True); await stop_bot(bid); W.pop(bid, None)
    for t in ("groups", "warns", "filters", "ai_usage"): q(f"DELETE FROM {t} WHERE bot_id=?", (bid,))
    q("DELETE FROM bots WHERE id=?", (bid,)); alog(bid, "Bot removed (Telegram bot itself is untouched)"); return {"ok": True}

@app.post("/api/bots/{bid}/profile")
async def profile(bid: int, req: Request):
    sess(req, True); d = await req.json(); row = q("SELECT token_enc FROM bots WHERE id=?", (bid,), one=True)
    if not row: raise HTTPException(404, "Bot not found")
    b = Bot(FERNET.decrypt(row["token_enc"].encode()).decode())
    try:
        if d.get("name"): await b.set_my_name(name=str(d["name"])[:64])
        if "description" in d: await b.set_my_description(description=str(d["description"])[:512])
        if "short" in d: await b.set_my_short_description(short_description=str(d["short"])[:120])
    except TelegramAPIError as e: raise HTTPException(400, e.message)
    finally: await b.session.close()
    alog(bid, "Bot profile updated"); return {"ok": True}

@app.post("/api/bots/{bid}/groups")
async def set_group(bid: int, req: Request):
    sess(req, True); d = await req.json()
    try: cid, cd = int(d["chat_id"]), max(5, min(3600, int(d.get("ai_cd", 20))))
    except (KeyError, ValueError): raise HTTPException(400, "chat_id must be a number")
    grp(bid, cid); q("UPDATE groups SET ai_on=?, ai_cd=? WHERE bot_id=? AND chat_id=?", (int(bool(d.get("ai_on"))), cd, bid, cid))
    alog(bid, f"AI auto-reply {'ENABLED' if d.get('ai_on') else 'disabled'} for chat {cid}"); return {"ok": True}

def ai_view():
    c = ai_cfg(); return {**{k: v for k, v in c.items() if k not in ("key",)}, "key_masked": ("••••••••" + c["last4"]) if c.get("key") else ""}

@app.get("/api/ai")
async def ai_get(req: Request):
    sess(req); day0 = int(datetime.now().replace(hour=0, minute=0, second=0).timestamp())
    return {**ai_view(), "tokens_today": q("SELECT COALESCE(SUM(tokens),0) s FROM ai_usage WHERE ts>?", (day0,), one=True)["s"]}

@app.post("/api/ai")
async def ai_save(req: Request):
    sess(req, True); d, c = await req.json(), ai_cfg()
    try:
        base = str(d.get("base_url", "")).strip(); await asyncio.to_thread(safe_url, base)
        c.update(provider=str(d.get("provider", ""))[:40], base_url=base, model=str(d.get("model", ""))[:80], system=str(d.get("system", ""))[:2000],
                 temp=max(0, min(2, float(d.get("temp", 0.7)))), max_tokens=max(16, min(2000, int(d.get("max_tokens", 300)))), timeout=max(3, min(60, float(d.get("timeout", 20)))),
                 daily_tokens=max(0, int(d.get("daily_tokens") or 0)), context=bool(d.get("context")), exclude_kw=str(d.get("exclude_kw", ""))[:500], exclude_users=str(d.get("exclude_users", ""))[:500])
    except (ValueError, OSError) as e: raise HTTPException(400, str(e))
    key = str(d.get("key", "")).strip()
    if key: c["key"], c["last4"] = FERNET.encrypt(key.encode()).decode(), key[-4:]
    kset("ai", json.dumps(c)); alog(0, "AI settings saved"); return ai_view()

@app.post("/api/ai/toggle")
async def ai_toggle(req: Request):
    sess(req, True); c = ai_cfg(); on = bool((await req.json()).get("on"))
    if on and not c.get("key"): raise HTTPException(400, "Save an API key first")
    c["on"] = on; kset("ai", json.dumps(c)); alog(0, f"AI provider {'connected' if on else 'disconnected'}"); return {"on": on}

@app.post("/api/ai/test")
async def ai_test(req: Request):
    sess(req, True)
    try: txt, tok = await ai_chat([{"role": "user", "content": "Reply with the single word: OK"}]); return {"ok": True, "reply": txt[:80], "tokens": tok}
    except Exception as e: raise HTTPException(400, f"{type(e).__name__}: {e}"[:200])

@app.get("/api/logs")
async def logs(req: Request): sess(req); return [dict(r) for r in q("SELECT * FROM logs ORDER BY ts DESC LIMIT 100")]

if __name__ == "__main__":
    uvicorn.run(app, host=E.get("HOST", "127.0.0.1"), port=int(E.get("PORT", "8000")), proxy_headers=True, forwarded_allow_ips=E.get("FORWARDED_IPS", "127.0.0.1"))
