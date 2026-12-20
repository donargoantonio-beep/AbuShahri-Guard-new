import os, re, json, time, asyncio, logging, datetime
from collections import defaultdict, deque
from typing import Optional
import discord
from discord.ext import commands
from discord import app_commands
from discord.ui import View, Button, Modal, TextInput
import config, extras

os.makedirs(config.LOGS_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.FileHandler(config.BOT_LOG_FILE, encoding="utf-8"), logging.StreamHandler()],
)
log = logging.getLogger("bot")

intents = discord.Intents.default()
intents.message_content = True
intents.guilds = True
intents.members = True
intents.voice_states = True

class KingdomBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!nobot!", intents=intents, help_command=None)

    async def setup_hook(self):
        load_all_state()
        if config.GUILD_ID:
            g = discord.Object(id=config.GUILD_ID)
            self.tree.copy_global_to(guild=g)
            await self.tree.sync(guild=g)
        else:
            await self.tree.sync()
        log.info("✅ تم مزامنة الأوامر")

bot = KingdomBot()

# الحالة العامة
VOICE_CHANNEL_ID = 0
USER_WARNINGS = {}
saved_roles = {}
protected_users_list = []
protected_roles_list = []
deputy_user_ids = []
trusted_bots = []
arrest_records = {}
ministers = {}
defense_status = "عادي 🟢"
SPAM_TRACKER = {}
NUKE_TRACKER = defaultdict(lambda: defaultdict(lambda: defaultdict(deque)))
NUKE_STRIKES = defaultdict(lambda: defaultdict(int))
RATE_LIMIT_TRACKER = defaultdict(lambda: defaultdict(deque))
GUILD_CACHE = defaultdict(lambda: {"channels": {}, "roles": {}})

# ═══════ JSON ═══════
def _read_json(path, default):
    if not os.path.exists(path): return default
    try:
        with open(path, "r", encoding="utf-8") as f: return json.load(f)
    except: return default

def _write_json(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f: json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception as e: log.error("خطأ حفظ %s: %s", path, e)

async def async_save_json(path, data):
    await asyncio.to_thread(_write_json, path, data)

def load_all_state():
    global VOICE_CHANNEL_ID, saved_roles, protected_users_list, protected_roles_list
    global deputy_user_ids, trusted_bots, arrest_records, ministers, defense_status, NUKE_STRIKES, GUILD_CACHE

    raw_w = _read_json(config.WARNINGS_FILE, {})
    USER_WARNINGS.clear()
    for k, v in raw_w.items():
        try: USER_WARNINGS[int(k)] = v
        except: pass

    st = _read_json(config.STATE_FILE, {})
    protected_users_list[:] = [int(x) for x in st.get("protected_users", [])]
    protected_roles_list[:] = [int(x) for x in st.get("protected_roles", [])]
    deputy_user_ids[:] = [int(x) for x in st.get("deputies", [])]
    trusted_bots[:] = [int(x) for x in st.get("trusted_bots", [])]
    VOICE_CHANNEL_ID = int(st.get("voice_channel_id", 0) or 0)
    saved_roles.clear()
    for k, v in st.get("saved_roles", {}).items():
        try: saved_roles[int(k)] = v
        except: pass
    arrest_records.clear()
    for k, v in st.get("arrest_records", {}).items():
        try: arrest_records[int(k)] = v
        except: pass
    ministers.clear()
    for k, v in st.get("ministers", {}).items():
        try: ministers[int(k)] = v
        except: pass
    defense_status = st.get("defense_status", "عادي 🟢")

    strikes = _read_json(config.ANTINUKE_FILE, {})
    NUKE_STRIKES.clear()
    for gid, users in strikes.items():
        try:
            gid_i = int(gid)
            for uid, c in users.items(): NUKE_STRIKES[gid_i][int(uid)] = c
        except: pass

    raw_cache = _read_json(config.GUILD_CACHE_FILE, {})
    GUILD_CACHE.clear()
    for gid, data in raw_cache.items():
        try:
            GUILD_CACHE[int(gid)] = {
                "channels": {int(k): v for k, v in data.get("channels", {}).items()},
                "roles": {int(k): v for k, v in data.get("roles", {}).items()},
            }
        except: pass

async def save_state():
    data = {
        "protected_users": protected_users_list,
        "protected_roles": protected_roles_list,
        "deputies": deputy_user_ids,
        "trusted_bots": trusted_bots,
        "voice_channel_id": VOICE_CHANNEL_ID,
        "saved_roles": {str(k): v for k, v in saved_roles.items()},
        "arrest_records": {str(k): v for k, v in arrest_records.items()},
        "ministers": {str(k): v for k, v in ministers.items()},
        "defense_status": defense_status,
    }
    await async_save_json(config.STATE_FILE, data)

async def save_warnings():
    await async_save_json(config.WARNINGS_FILE, {str(k): v for k, v in USER_WARNINGS.items()})

async def save_nuke_strikes():
    data = {str(g): {str(u): c for u, c in us.items()} for g, us in NUKE_STRIKES.items()}
    await async_save_json(config.ANTINUKE_FILE, data)

async def save_guild_cache():
    data = {str(g): {"channels": {str(k): v for k, v in d["channels"].items()}, "roles": {str(k): v for k, v in d["roles"].items()}} for g, d in GUILD_CACHE.items()}
    await async_save_json(config.GUILD_CACHE_FILE, data)

# ═══════ البحث الذكي ═══════
def find_role(guild, cfg):
    if cfg.get("id"):
        r = guild.get_role(cfg["id"])
        if r: return r
    for name in cfg["names"]:
        r = discord.utils.get(guild.roles, name=name)
        if r: return r
    names_lower = [n.lower() for n in cfg["names"]]
    for r in guild.roles:
        if r.name.lower() in names_lower: return r
    for r in guild.roles:
        if any(n in r.name.lower() for n in names_lower): return r
    return None

def find_channel(guild, cfg, channel_type="text"):
    if cfg.get("id"):
        ch = guild.get_channel(cfg["id"])
        if ch:
            if channel_type == "text" and isinstance(ch, discord.TextChannel): return ch
            if channel_type == "voice" and isinstance(ch, discord.VoiceChannel): return ch
            if channel_type == "category" and isinstance(ch, discord.CategoryChannel): return ch
    if channel_type == "text": channels = guild.text_channels
    elif channel_type == "voice": channels = guild.voice_channels
    elif channel_type == "category": channels = guild.categories
    else: channels = guild.channels
    for name in cfg["names"]:
        for ch in channels:
            if ch.name == name: return ch
    for name in cfg["names"]:
        for ch in channels:
            if ch.name.startswith(name): return ch
    names_lower = [n.lower() for n in cfg["names"]]
    for ch in channels:
        for n in names_lower:
            if n in ch.name.lower(): return ch
    return None

def get_role_jail(g): return find_role(g, config.ROLE_JAIL)
def get_ch_admin_review(g): return find_channel(g, config.CH_ADMIN_REVIEW, "text")
def get_ch_jail(g): return find_channel(g, config.CH_JAIL, "text")
def get_ch_log_manual(g): return find_channel(g, config.CH_LOG_MANUAL, "text")
def get_ch_log_auto(g): return find_channel(g, config.CH_LOG_AUTO, "text")
def get_ch_log_changes(g): return find_channel(g, config.CH_LOG_CHANGES, "text")
def get_ch_log_nuke(g): return find_channel(g, config.CH_LOG_NUKE, "text")
def get_ch_log_leave(g): return find_channel(g, config.CH_LOG_LEAVE, "text")
def get_ch_log_guild(g): return find_channel(g, config.CH_LOG_GUILD, "text")
def get_ch_welcome(g): return find_channel(g, config.CH_WELCOME, "text")
def get_ch_announce(g): return find_channel(g, config.CH_ANNOUNCE, "text")

# ═══════ الصلاحيات ═══════
def is_owner(user_id): return user_id == config.BOT_OWNER_ID
def is_deputy(user_id): return user_id in deputy_user_ids
def has_control(user_id): return is_owner(user_id) or is_deputy(user_id)

def is_exempted(member):
    if member is None: return False
    uid = member.id
    if is_owner(uid) or is_deputy(uid): return True
    if isinstance(member, discord.Member):
        if member.guild and uid == member.guild.owner_id: return True
        if any(r.id in protected_roles_list for r in member.roles): return True
    if uid in protected_users_list: return True
    if getattr(member, "bot", False) and uid in trusted_bots: return True
    return False

async def require_control(interaction):
    if has_control(interaction.user.id): return True
    if interaction.guild and interaction.user.id == interaction.guild.owner_id: return True
    await interaction.response.send_message("🔒 **عذراً** — هذا الأمر مخصص لـ **مالك البوت والنواب** فقط.\n🇸🇦〢Kingdom of Saudi Arabia", ephemeral=True)
    return False

async def require_owner(interaction):
    if is_owner(interaction.user.id): return True
    if interaction.guild and interaction.user.id == interaction.guild.owner_id: return True
    await interaction.response.send_message("🔒 **عذراً** — هذا الأمر مخصص لـ **مالك البوت** فقط.\n🇸🇦〢Kingdom of Saudi Arabia", ephemeral=True)
    return False

def can_act_on(actor, target, guild):
    me = guild.me
    if target.id == me.id: return False, "❌ لا أستطيع معاقبة نفسي."
    if target.id == guild.owner_id: return False, "❌ لا يمكن معاقبة مالك السيرفر."
    if is_exempted(target): return False, "🛡️ هذا العضو محمي من العقوبات."
    if target.top_role >= me.top_role: return False, f"❌ رتبة {target.mention} أعلى أو تساوي رتبة البوت."
    if isinstance(actor, discord.Member) and actor.id != me.id:
        if not is_owner(actor.id) and not is_deputy(actor.id):
            if actor.guild and actor.id != actor.guild.owner_id:
                if target.top_role >= actor.top_role: return False, "❌ لا تستطيع معاقبة عضو رتبته أعلى أو تساوي رتبتك."
    return True, ""

def bot_can_manage(target, guild):
    me = guild.me
    if isinstance(target, discord.Member):
        if target.id == guild.owner_id: return False, "لا أستطيع تعديل مالك السيرفر"
        if target.top_role >= me.top_role: return False, "رتبته أعلى أو تساوي رتبة البوت"
    if isinstance(target, discord.Role):
        if target.is_default(): return False, "لا يمكن تعديل @everyone"
        if target >= me.top_role: return False, "الرتبة أعلى أو تساوي رتبة البوت"
    return True, ""

def check_rate_limit(user_id, command):
    if command not in config.RATE_LIMITS: return True, 0
    limit = config.RATE_LIMITS[command]
    now = time.time()
    dq = RATE_LIMIT_TRACKER[user_id][command]
    while dq and now - dq[0] > limit["window"]: dq.popleft()
    if len(dq) >= limit["max"]:
        wait = int(limit["window"] - (now - dq[0])) + 1
        return False, wait
    dq.append(now)
    return True, 0

# ═══════ نظام التوقيف ═══════
async def get_or_create_jail_channel(guild, jail_role):
    channel = get_ch_jail(guild)
    if channel is None:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            jail_role: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
        }
        try:
            channel = await guild.create_text_channel("quarantine-zone", overwrites=overwrites)
        except discord.Forbidden: return None
    else:
        try:
            await channel.set_permissions(jail_role, view_channel=True, send_messages=True, read_message_history=True)
            await channel.set_permissions(guild.default_role, view_channel=False)
        except Exception: pass
    return channel

async def send_detention_report(guild, member, reason, duration_text="دائم", issued_by=None, evidence=None):
    log_ch = get_ch_log_manual(guild) if issued_by else get_ch_log_auto(guild)
    if not log_ch: log_ch = get_ch_admin_review(guild)
    if not log_ch: return
    now = discord.utils.utcnow()
    embed = discord.Embed(title="🏛️〢قرار توقيف رسمي", description="━━━━━━━━━━━━━━━━━━━━━━━━━\nصدر قرار التوقيف من إدارة المملكة\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=now)
    embed.set_author(name=str(member), icon_url=member.display_avatar.url)
    embed.add_field(name="🚔 المتوقف", value=f"{member.mention}\n`{member.id}`", inline=False)
    embed.add_field(name="⚖️ التهمة", value=f"```{reason or 'لم تُحدد'}```", inline=False)
    embed.add_field(name="⏱️ المدة", value=duration_text, inline=True)
    embed.add_field(name="📅 التاريخ", value=now.strftime("%Y-%m-%d"), inline=True)
    embed.add_field(name="🕐 الوقت", value=now.strftime("%H:%M"), inline=True)
    embed.add_field(name="👮 القاضي المُنفِّذ", value=issued_by.mention if issued_by else "🤖 النظام التلقائي", inline=False)
    if evidence: embed.add_field(name="📎 الدليل", value=evidence[:1024], inline=False)
    embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام العدالة")
    try: await log_ch.send(embed=embed)
    except Exception as e: log.warning("فشل إرسال تقرير التوقيف: %s", e)

async def apply_jail(guild, member, reason, duration_text="دائم", issued_by=None):
    if is_exempted(member): return False, "🛡️ هذا العضو محمي، لا يمكن توقيفه."
    if not isinstance(member, discord.Member): return False, "❌ العضو غير موجود في السيرفر."
    ok, why = bot_can_manage(member, guild)
    if not ok: return False, f"❌ لا أستطيع توقيف {member.mention}: {why}"
    jail_role = get_role_jail(guild)
    if not jail_role: return False, "❌ لم أجد رتبة التوقيف. أضف آيديها في config.py."
    if jail_role >= guild.me.top_role: return False, "❌ رتبة التوقيف أعلى من رتبة البوت."
    try:
        if jail_role not in member.roles:
            saved_roles[member.id] = [r.id for r in member.roles if r != guild.default_role and r != jail_role]
        await get_or_create_jail_channel(guild, jail_role)
        await member.edit(roles=[jail_role], reason=reason)
        if member.voice:
            try: await member.move_to(None)
            except: pass
        await save_state()
        await send_detention_report(guild, member, reason, duration_text, issued_by)
        return True, "🚔 تم تطبيق قرار التوقيف بنجاح."
    except discord.Forbidden: return False, "❌ البوت لا يملك صلاحية تعديل رتب هذا العضو."
    except Exception as e: return False, f"❌ فشل التوقيف: {e}"

async def remove_jail(guild, member):
    jail_role = get_role_jail(guild)
    if jail_role and jail_role in member.roles:
        try: await member.remove_roles(jail_role)
        except Exception as e: log.warning("فشل إزالة رتبة التوقيف: %s", e)
    if member.id in saved_roles:
        role_ids = saved_roles.pop(member.id)
        roles_to_restore = [guild.get_role(rid) for rid in role_ids if guild.get_role(rid) and guild.get_role(rid) < guild.me.top_role]
        if roles_to_restore:
            try: await member.add_roles(*roles_to_restore, reason="فك التوقيف")
            except Exception as e: log.warning("فشل استعادة الرتب: %s", e)
    await save_state()
    return True, "🔓 تم الإفراج عن العضو واستعادة الرتب."

# ═══════ Anti-Nuke ═══════
def _now(): return time.time()
def _prune_deque(dq, window):
    cutoff = _now() - window
    while dq and dq[0] < cutoff: dq.popleft()

def record_action(guild_id, user_id, action):
    if action not in config.ANTI_NUKE_THRESHOLDS: return 0
    limit = config.ANTI_NUKE_THRESHOLDS[action]
    dq = NUKE_TRACKER[guild_id][user_id][action]; dq.append(_now()); _prune_deque(dq, limit["seconds"])
    return len(dq)

def is_nuke(guild_id, user_id, action):
    if action not in config.ANTI_NUKE_THRESHOLDS: return False
    limit = config.ANTI_NUKE_THRESHOLDS[action]
    dq = NUKE_TRACKER[guild_id][user_id][action]; _prune_deque(dq, limit["seconds"])
    return len(dq) > limit["count"]

def clear_user_tracker(guild_id, user_id, action=None):
    if guild_id in NUKE_TRACKER and user_id in NUKE_TRACKER[guild_id]:
        if action: NUKE_TRACKER[guild_id][user_id][action].clear()
        else: NUKE_TRACKER[guild_id][user_id].clear()

async def get_audit_executor(guild, action, target_id, limit=5):
    try:
        async for entry in guild.audit_logs(limit=limit, action=action):
            if entry.target and entry.target.id == target_id:
                age = (discord.utils.utcnow() - entry.created_at).total_seconds()
                if age < 15: return entry.user
    except Exception: pass
    return None

async def send_nuke_log(guild, title, color, fields):
    log_ch = get_ch_log_nuke(guild) or get_ch_admin_review(guild)
    if not log_ch: return
    embed = discord.Embed(title=title, color=color, timestamp=discord.utils.utcnow())
    for name, value in fields.items(): embed.add_field(name=name, value=str(value)[:1024], inline=False)
    try: await log_ch.send(embed=embed)
    except: pass

async def punish_nuker(guild, member, action, count):
    if member is None: return "لم أعرف من نفّذ العملية."
    if member.id == guild.owner_id: return "لا يمكن معاقبة مالك السيرفر."
    if is_exempted(member): return "العضو محمي -- لم تطبق العقوبة."
    NUKE_STRIKES[guild.id][member.id] += 1
    strikes = NUKE_STRIKES[guild.id][member.id]
    await save_nuke_strikes()
    reason = f"Anti-Nuke: {action} (المرة {strikes})"
    if config.GRADUATED_NUKE_PUNISHMENT:
        if strikes == 1:
            ok, msg = await apply_jail(guild, member, reason + " [توقيف مؤقت 24 ساعة]")
            if ok:
                extras.add_temp_action({"guild_id": guild.id, "user_id": member.id, "type": "jail", "until": time.time()+86400, "moderator": bot.user.id, "reason": f"Anti-Nuke: {action}"})
                return f"🚔 توقيف مؤقت **24 ساعة** لـ {member.mention} (نيك #1)"
            return f"❌ فشل التوقيف: {msg}"
        else:
            ok, msg = await apply_jail(guild, member, reason + " [توقيف دائم]")
            return f"🚔 توقيف **دائم** لـ {member.mention} (نيك #{strikes})" if ok else f"❌ فشل التوقيف: {msg}"
    if config.ANTI_NUKE_PUNISHMENT == "jail":
        ok, msg = await apply_jail(guild, member, reason); return msg
    return "عوقب"

async def handle_nuke_event(guild, member, action, target_desc, restore_func=None):
    if not config.ANTI_NUKE_ENABLED or member is None: return
    if member.bot and member.id in trusted_bots: return
    if is_exempted(member): return
    count = record_action(guild.id, member.id, action)
    if not is_nuke(guild.id, member.id, action): return
    log.warning("NUKE detected: %s -- %s x %d", member, action, count)
    if restore_func:
        try: await restore_func()
        except Exception as e: log.exception("فشل الاسترجاع: %s", e)
    punishment = await punish_nuker(guild, member, action, count)
    action_names = {"channel_delete":"🗑️ حذف روم","channel_create":"➕ إنشاء روم","channel_update":"✏️ تعديل روم","role_delete":"🗑️ حذف رتبة","role_create":"➕ إنشاء رتبة","role_update":"✏️ تعديل رتبة","ban":"🔨 حظر جماعي","kick":"👞 طرد جماعي","bot_add":"🤖 إضافة بوت","webhook_create":"🔗 إنشاء Webhook"}
    embed = discord.Embed(title="🚨 محاولة تخريب", description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم كشف نشاط تخريبي وصدّه**\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=discord.utils.utcnow())
    embed.set_author(name=str(member), icon_url=member.display_avatar.url)
    embed.add_field(name="👤 المخرب", value=f"{member.mention}\n`{member.id}`", inline=False)
    embed.add_field(name="⚔️ العملية", value=action_names.get(action, action), inline=True)
    embed.add_field(name="📊 عدد العمليات", value=f"**{count}** خلال {config.ANTI_NUKE_THRESHOLDS[action]['seconds']}ث", inline=True)
    embed.add_field(name="🎯 الهدف", value=target_desc[:500], inline=False)
    embed.add_field(name="🔨 العقوبة", value=punishment, inline=False)
    embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام الحماية")
    log_ch = get_ch_log_nuke(guild) or get_ch_admin_review(guild)
    if log_ch:
        try: await log_ch.send(embed=embed)
        except: pass
    clear_user_tracker(guild.id, member.id, action)

# ═══════ النسخ الاحتياطية ═══════
def _backup_meta_load(): return _read_json(config.BACKUP_FILE, {"names": [], "icons": [], "banners": []})
def _backup_meta_save(data): _write_json(config.BACKUP_FILE, data)
def _add_to_history(lst, value, max_len):
    if value in lst: lst.remove(value)
    lst.insert(0, value); del lst[max_len:]

def backup_guild_name(guild):
    if not config.BACKUP_ENABLED: return
    meta = _backup_meta_load(); _add_to_history(meta["names"], guild.name, 10); _backup_meta_save(meta)

async def restore_guild_name(guild):
    meta = _backup_meta_load()
    if len(meta["names"]) < 2: return False, "❌ لا يوجد اسم قديم محفوظ."
    previous = meta["names"][1]
    try:
        await guild.edit(name=previous, reason="Anti-Nuke: استرجاع الاسم")
        return True, f"✅ تم استرجاع الاسم: {previous}"
    except Exception as e: return False, f"❌ فشل الاسترجاع: {e}"

async def backup_guild_icon(guild):
    if not config.BACKUP_ENABLED or not guild.icon: return
    try:
        filename = f"{guild.id}_{int(_now())}.png"
        filepath = os.path.join(config.ICONS_DIR, filename)
        async with bot.http._HTTPClient__session.get(guild.icon.url) as resp:
            if resp.status == 200:
                with open(filepath, "wb") as f: f.write(await resp.read())
        meta = _backup_meta_load()
        _add_to_history(meta["icons"], {"url": guild.icon.url, "file": filename, "timestamp": int(_now())}, config.BACKUP_MAX_ICONS)
        meta["icons"] = meta["icons"][:config.BACKUP_MAX_ICONS]
        _backup_meta_save(meta)
    except Exception as e: log.warning("فشل حفظ الأيقونة: %s", e)

async def restore_guild_icon(guild):
    meta = _backup_meta_load()
    if len(meta["icons"]) < 2: return False, "❌ لا توجد أيقونة قديمة محفوظة."
    prev = meta["icons"][1]
    filepath = os.path.join(config.ICONS_DIR, prev["file"])
    if not os.path.exists(filepath): return False, "❌ ملف الأيقونة القديمة غير موجود."
    try:
        with open(filepath, "rb") as f: await guild.edit(icon=f.read(), reason="Anti-Nuke: استرجاع الأيقونة")
        return True, "✅ تم استرجاع الأيقونة."
    except Exception as e: return False, f"❌ فشل الاسترجاع: {e}"

async def backup_guild_banner(guild):
    if not config.BACKUP_ENABLED or not guild.banner: return
    try:
        filename = f"{guild.id}_{int(_now())}.png"
        filepath = os.path.join(config.BANNERS_DIR, filename)
        async with bot.http._HTTPClient__session.get(guild.banner.url) as resp:
            if resp.status == 200:
                with open(filepath, "wb") as f: f.write(await resp.read())
        meta = _backup_meta_load()
        _add_to_history(meta["banners"], {"url": guild.banner.url, "file": filename, "timestamp": int(_now())}, config.BACKUP_MAX_BANNERS)
        meta["banners"] = meta["banners"][:config.BACKUP_MAX_BANNERS]
        _backup_meta_save(meta)
    except Exception as e: log.warning("فشل حفظ البانر: %s", e)

async def restore_guild_banner(guild):
    meta = _backup_meta_load()
    if len(meta["banners"]) < 2: return False, "❌ لا يوجد بانر قديم محفوظ."
    prev = meta["banners"][1]
    filepath = os.path.join(config.BANNERS_DIR, prev["file"])
    if not os.path.exists(filepath): return False, "❌ ملف البانر القديم غير موجود."
    try:
        with open(filepath, "rb") as f: await guild.edit(banner=f.read(), reason="Anti-Nuke: استرجاع البانر")
        return True, "✅ تم استرجاع البانر."
    except Exception as e: return False, f"❌ فشل الاسترجاع: {e}"

# ═══════ Cache الرومات والرتب ═══════
def snapshot_channel(channel):
    base = {"name": channel.name, "position": channel.position, "category_id": channel.category_id}
    overwrites = {}
    for target, ow in channel.overwrites.items():
        allow, deny = ow.pair()
        overwrites[str(target.id)] = {"type": "role" if isinstance(target, discord.Role) else "member", "allow": allow.value, "deny": deny.value}
    base["overwrites"] = overwrites
    if isinstance(channel, discord.TextChannel):
        base.update({"kind":"text","topic":channel.topic,"nsfw":channel.nsfw,"slowmode":channel.slowmode_delay})
    elif isinstance(channel, discord.VoiceChannel):
        base.update({"kind":"voice","bitrate":channel.bitrate,"user_limit":channel.user_limit})
    elif isinstance(channel, discord.CategoryChannel): base["kind"] = "category"
    elif isinstance(channel, discord.StageChannel): base["kind"] = "stage"
    else: base["kind"] = "unknown"
    return base

def snapshot_role(role):
    return {"name": role.name, "color": role.color.value, "permissions": role.permissions.value, "position": role.position, "hoist": role.hoist, "mentionable": role.mentionable, "unicode_emoji": role.unicode_emoji}

def rebuild_overwrites(guild, overwrites_data):
    result = {}
    for tid_str, ow in overwrites_data.items():
        tid = int(tid_str)
        target = guild.get_role(tid) if ow["type"] == "role" else guild.get_member(tid)
        if target:
            result[target] = discord.PermissionOverwrite.from_pair(discord.Permissions(ow["allow"]), discord.Permissions(ow["deny"]))
    return result

async def cache_full_guild(guild):
    channels_data = {ch.id: snapshot_channel(ch) for ch in guild.channels}
    roles_data = {r.id: snapshot_role(r) for r in guild.roles if not r.is_default() and not r.managed}
    GUILD_CACHE[guild.id] = {"channels": channels_data, "roles": roles_data}
    await save_guild_cache()

async def restore_channel_from_cache(guild, ch_id):
    cache = GUILD_CACHE.get(guild.id)
    if not cache or ch_id not in cache["channels"]: return None
    data = cache["channels"][ch_id]
    category = guild.get_channel(data.get("category_id")) if data.get("category_id") else None
    if category and not isinstance(category, discord.CategoryChannel): category = None
    try:
        overwrites = rebuild_overwrites(guild, data.get("overwrites", {}))
        kind = data.get("kind")
        if kind == "text":
            new_ch = await guild.create_text_channel(name=data["name"], category=category, position=data["position"], topic=data.get("topic"), nsfw=data.get("nsfw", False), slowmode_delay=data.get("slowmode", 0), overwrites=overwrites, reason="Anti-Nuke: استرجاع روم")
        elif kind == "voice":
            new_ch = await guild.create_voice_channel(name=data["name"], category=category, position=data["position"], bitrate=data.get("bitrate", 64000), user_limit=data.get("user_limit", 0), overwrites=overwrites, reason="Anti-Nuke: استرجاع روم")
        elif kind == "category":
            new_ch = await guild.create_category(name=data["name"], position=data["position"], overwrites=overwrites, reason="Anti-Nuke: استرجاع قسم")
        elif kind == "stage":
            new_ch = await guild.create_stage_channel(name=data["name"], category=category, position=data["position"], overwrites=overwrites, reason="Anti-Nuke: استرجاع روم")
        else: return None
        cache["channels"][new_ch.id] = snapshot_channel(new_ch)
        if ch_id in cache["channels"]: del cache["channels"][ch_id]
        await save_guild_cache()
        return new_ch
    except Exception as e:
        log.exception("فشل استرجاع الروم: %s", e); return None

async def restore_role_from_cache(guild, role_id):
    cache = GUILD_CACHE.get(guild.id)
    if not cache or role_id not in cache["roles"]: return None
    data = cache["roles"][role_id]
    try:
        new_role = await guild.create_role(name=data["name"], color=discord.Color(data.get("color", 0)), permissions=discord.Permissions(data.get("permissions", 0)), hoist=data.get("hoist", False), mentionable=data.get("mentionable", False), unicode_emoji=data.get("unicode_emoji"), reason="Anti-Nuke: استرجاع رتبة")
        try: await new_role.edit(position=data.get("position", new_role.position))
        except: pass
        cache["roles"][new_role.id] = snapshot_role(new_role)
        if role_id in cache["roles"]: del cache["roles"][role_id]
        await save_guild_cache()
        return new_role
    except Exception as e:
        log.exception("فشل استرجاع الرتبة: %s", e); return None

# ═══════ أحداث Anti-Nuke ═══════
@bot.event
async def on_guild_channel_delete(channel):
    guild = channel.guild
    await asyncio.sleep(0.7)
    cache = GUILD_CACHE.get(guild.id, {})
    cached_data = cache.get("channels", {}).get(channel.id, snapshot_channel(channel))
    GUILD_CACHE[guild.id]["channels"][channel.id] = cached_data
    await save_guild_cache()
    executor = await get_audit_executor(guild, discord.AuditLogAction.channel_delete, channel.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    await restore_channel_from_cache(guild, channel.id)
    if executor:
        log_ch = get_ch_log_changes(guild)
        if log_ch:
            embed = discord.Embed(title="🗑️ حذف روم", description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم حذف روم من السيرفر**\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=discord.utils.utcnow())
            embed.add_field(name="📍 الروم المحذوف", value=f"`{channel.name}`", inline=False)
            embed.add_field(name="👮 بواسطة", value=executor.mention, inline=True)
            embed.add_field(name="🔄 الحالة", value="تم استرجاع الروم تلقائياً", inline=True)
            embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق التعديلات")
            try: await log_ch.send(embed=embed)
            except: pass
        await handle_nuke_event(guild, executor, "channel_delete", f"{channel.name} ({channel.id})")
    else:
        await send_nuke_log(guild, "⚠️ حذف روم (بدون معرفة الفاعل)", discord.Color.orange(), {"الروم المحذوف": channel.name})

@bot.event
async def on_guild_channel_create(channel):
    guild = channel.guild
    GUILD_CACHE[guild.id]["channels"][channel.id] = snapshot_channel(channel)
    await save_guild_cache()
    await asyncio.sleep(0.5)
    executor = await get_audit_executor(guild, discord.AuditLogAction.channel_create, channel.id)
    if executor and not is_exempted(executor):
        log_ch = get_ch_log_changes(guild)
        if log_ch:
            embed = discord.Embed(title="📁 إنشاء روم", description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم إنشاء روم جديد**\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.green(), timestamp=discord.utils.utcnow())
            embed.add_field(name="📍 الروم", value=f"{channel.mention}\n`{channel.name}`", inline=False)
            embed.add_field(name="🔧 النوع", value=type(channel).__name__.replace("Channel",""), inline=True)
            embed.add_field(name="👮 بواسطة", value=executor.mention, inline=True)
            embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق التعديلات")
            try: await log_ch.send(embed=embed)
            except: pass
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    if executor:
        async def delete_new_channel():
            try: await channel.delete(reason="Anti-Nuke: حذف روم منشأ")
            except: pass
        await handle_nuke_event(guild, executor, "channel_create", f"{channel.name} ({channel.id})", restore_func=delete_new_channel)

@bot.event
async def on_guild_channel_update(before, after):
    guild = after.guild
    GUILD_CACHE[guild.id]["channels"][after.id] = snapshot_channel(after)
    await save_guild_cache()
    await asyncio.sleep(0.5)
    executor = await get_audit_executor(guild, discord.AuditLogAction.channel_update, after.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    if executor: await handle_nuke_event(guild, executor, "channel_update", after.name)

@bot.event
async def on_guild_role_delete(role):
    guild = role.guild
    if role.is_default() or role.managed: return
    GUILD_CACHE[guild.id]["roles"][role.id] = snapshot_role(role)
    await save_guild_cache()
    await asyncio.sleep(0.7)
    executor = await get_audit_executor(guild, discord.AuditLogAction.role_delete, role.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    await restore_role_from_cache(guild, role.id)
    log_ch = get_ch_log_changes(guild)
    if log_ch:
        embed = discord.Embed(title="🗑️ حذف رتبة", description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم حذف رتبة من السيرفر**\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=discord.utils.utcnow())
        embed.add_field(name="👑 الرتبة", value=f"`{role.name}`", inline=False)
        if executor: embed.add_field(name="👮 بواسطة", value=executor.mention, inline=False)
        embed.add_field(name="🔄 الحالة", value="تم استرجاع الرتبة تلقائياً", inline=False)
        embed.set_footer
        @bot.event
async def on_guild_role_delete(role):
    guild = role.guild
    if role.is_default() or role.managed: return
    GUILD_CACHE[guild.id]["roles"][role.id] = snapshot_role(role)
    await save_guild_cache()
    await asyncio.sleep(0.7)
    executor = await get_audit_executor(guild, discord.AuditLogAction.role_delete, role.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    await restore_role_from_cache(guild, role.id)
    log_ch = get_ch_log_changes(guild)
    if log_ch:
        embed = discord.Embed(title="🗑️ حذف رتبة", description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم حذف رتبة من السيرفر**\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=discord.utils.utcnow())
        embed.add_field(name="👑 الرتبة", value=f"`{role.name}`", inline=False)
        if executor: embed.add_field(name="👮 بواسطة", value=executor.mention, inline=False)
        embed.add_field(name="🔄 الحالة", value="تم استرجاع الرتبة تلقائياً", inline=False)
        embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق التعديلات")
        try: await log_ch.send(embed=embed)
        except: pass
    if executor: await handle_nuke_event(guild, executor, "role_delete", role.name)

@bot.event
async def on_guild_role_create(role):
    guild = role.guild
    if role.managed: return
    GUILD_CACHE[guild.id]["roles"][role.id] = snapshot_role(role)
    await save_guild_cache()
    await asyncio.sleep(0.5)
    executor = await get_audit_executor(guild, discord.AuditLogAction.role_create, role.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    if executor:
        async def delete_new_role():
            try: await role.delete(reason="Anti-Nuke: حذف رتبة منشأة")
            except: pass
        await handle_nuke_event(guild, executor, "role_create", role.name, restore_func=delete_new_role)

@bot.event
async def on_guild_role_update(before, after):
    guild = after.guild
    if after.is_default() or after.managed: return
    if before.permissions != after.permissions and after.id in protected_roles_list:
        try: await after.edit(permissions=before.permissions, reason="Anti-Nuke: إرجاع صلاحيات رتبة محمية")
        except Exception as e: log.warning("فشل إرجاع الرتبة المحمية: %s", e)
    GUILD_CACHE[guild.id]["roles"][after.id] = snapshot_role(after)
    await save_guild_cache()
    await asyncio.sleep(0.5)
    executor = await get_audit_executor(guild, discord.AuditLogAction.role_update, after.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    if executor: await handle_nuke_event(guild, executor, "role_update", after.name)

@bot.event
async def on_member_ban(guild, user):
    await asyncio.sleep(0.7)
    executor = await get_audit_executor(guild, discord.AuditLogAction.ban, user.id)
    if executor and (executor.id == bot.user.id or is_exempted(executor)): return
    if not executor: return
    target_is_protected = user.id == config.BOT_OWNER_ID or user.id in deputy_user_ids or user.id in protected_users_list or user.id == guild.owner_id
    async def unban_user():
        try: await guild.unban(user, reason="Anti-Nuke: إلغاء حظر تخريبي")
        except: pass
    if target_is_protected:
        await unban_user()
        await apply_jail(guild, executor, f"حظر عضو محمي: {user}", issued_by=None)
        return
    await handle_nuke_event(guild, executor, "ban", f"{user} ({user.id})", restore_func=unban_user)

@bot.event
async def on_member_remove(member):
    guild = member.guild
    await asyncio.sleep(1.0)
    executor = await get_audit_executor(guild, discord.AuditLogAction.kick, member.id)
    if executor:
        if executor.id == bot.user.id or is_exempted(executor): return
        target_is_protected = member.id == config.BOT_OWNER_ID or member.id in deputy_user_ids or member.id in protected_users_list or member.id == guild.owner_id
        if target_is_protected:
            await apply_jail(guild, executor, f"طرد عضو محمي: {member}", issued_by=None)
            return
        await handle_nuke_event(guild, executor, "kick", f"{member} ({member.id})")
        return
    # لوق خروج عادي
    log_ch = get_ch_log_leave(guild)
    if log_ch:
        embed = discord.Embed(title="📤 عضو غادر المملكة", description=f"━━━━━━━━━━━━━━━━━━━━━━━━━\n\n**{member}** غادر السيرفر\n\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=discord.utils.utcnow())
        embed.set_author(name=str(member), icon_url=member.display_avatar.url)
        embed.add_field(name="👤 العضو", value=f"{member.mention}\n`{member.id}`", inline=False)
        embed.add_field(name="📊 الأعضاء الآن", value=f"**{guild.member_count}**", inline=True)
        embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق الخروج")
        try: await log_ch.send(embed=embed)
        except: pass

@bot.event
async def on_audit_log_entry_create(entry):
    guild = entry.guild
    if entry.action == discord.AuditLogAction.bot_add:
        target = entry.target
        if not isinstance(target, discord.Member) or is_exempted(entry.user): return
        if target.id not in trusted_bots:
            try: await target.kick(reason="Anti-Nuke: بوت غير موثوق")
            except: pass
            await handle_nuke_event(guild, entry.user, "bot_add", f"{target} ({target.id})")
    elif entry.action == discord.AuditLogAction.webhook_create:
        if is_exempted(entry.user): return
        await handle_nuke_event(guild, entry.user, "webhook_create", str(entry.target))

@bot.event
async def on_guild_update(before, after):
    guild = after
    if before.name != after.name:
        await asyncio.sleep(1)
        executor = await get_audit_executor(guild, discord.AuditLogAction.guild_update, guild.id)
        if executor and not is_exempted(executor) and executor.id != bot.user.id:
            await restore_guild_name(guild)
    if before.icon != after.icon:
        await asyncio.sleep(1)
        executor = await get_audit_executor(guild, discord.AuditLogAction.guild_update, guild.id)
        if executor and not is_exempted(executor) and executor.id != bot.user.id:
            await restore_guild_icon(guild)
    if before.banner != after.banner:
        await asyncio.sleep(1)
        executor = await get_audit_executor(guild, discord.AuditLogAction.guild_update, guild.id)
        if executor and not is_exempted(executor) and executor.id != bot.user.id:
            await restore_guild_banner(guild)

@bot.event
async def on_member_join(member):
    guild = member.guild
    # DM بالقوانين
    try:
        dm_embed = discord.Embed(title="🇸🇦〢Kingdom of Saudi Arabia", description=f"━━━━━━━━━━━━━━━━━━━━━━━━━\n\n**أهلاً وسهلاً بك في المملكة! 🎉**\n\nنرجو منك الاطلاع على القوانين:\n\n{config.RULES_TEXT}\n\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(0,122,61))
        dm_embed.set_footer(text="🇸🇦 نتشرف بانضمامك إلينا")
        await member.send(embed=dm_embed)
    except: pass

@bot.event
async def on_member_update(before, after):
    # حماية الأعضاء المحميين من سحب الرتب
    if before.roles != after.roles and is_exempted(after) and after.id != bot.user.id:
        removed = [r for r in before.roles if r not in after.roles]
        jail_role = get_role_jail(after.guild)
        meaningful = [r for r in removed if r != after.guild.default_role and r != jail_role]
        if meaningful:
            await asyncio.sleep(0.5)
            executor = await get_audit_executor(after.guild, discord.AuditLogAction.member_role_update, after.id)
            if executor and not is_exempted(executor) and executor.id != bot.user.id:
                try: await after.add_roles(*meaningful, reason="حماية: استرجاع رتب عضو محمي")
                except: pass
                await apply_jail(after.guild, executor, f"محاولة سحب رتب من عضو محمي: {after}")
    # حماية من التايم آوت
    if before.timed_out_until != after.timed_out_until and is_exempted(after) and after.timed_out_until:
        if after.timed_out_until > discord.utils.utcnow():
            await asyncio.sleep(0.5)
            executor = await get_audit_executor(after.guild, discord.AuditLogAction.member_update, after.id)
            if executor and not is_exempted(executor) and executor.id != bot.user.id:
                try: await after.timeout(None, reason="حماية: إزالة تايم آوت")
                except: pass
                await apply_jail(after.guild, executor, f"محاولة تايم آوت لعضو محمي: {after}")

@bot.event
async def on_message_delete(message):
    if message.author.bot or not message.guild: return
    log_ch = get_ch_log_changes(message.guild)
    if not log_ch: return
    embed = discord.Embed(title="🗑️ حذف رسالة", description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم حذف رسالة**\n━━━━━━━━━━━━━━━━━━━━━━━━━", color=discord.Color.from_rgb(139,0,0), timestamp=discord.utils.utcnow())
    embed.set_author(name=str(message.author), icon_url=message.author.display_avatar.url)
    embed.add_field(name="👤 صاحب الرسالة", value=f"{message.author.mention}\n`{message.author.id}`", inline=False)
    embed.add_field(name="📍 الروم", value=message.channel.mention, inline=True)
    embed.add_field(name="💬 المحتوى", value=f"```{(message.content or '')[:500] or '[مرفق/صورة]'}```", inline=False)
    embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق التعديلات")
    try: await log_ch.send(embed=embed)
    except: pass

@bot.event
async def on_message(message):
    if message.author.bot or not message.guild: return
    handled = await extras.process_message(bot, message)
    if handled: return
    await bot.process_commands(message)

# ═══════════════════════════════════════════════════════════════
# ⚔️ الأوامر (Slash Commands)
# ═══════════════════════════════════════════════════════════════

def setup_commands():
    # ─── أمنية ───
    @bot.tree.command(name="تفتيش_المملكة", description="🛡️ تفتيش أمني شامل")
    async def inspect_kingdom(interaction: discord.Interaction):
        if not await require_control(interaction): return
        data = _read_json(config.STATE_FILE, {})
        embed = discord.Embed(title="🛡️ تقرير تفتيش المملكة", description=f"بواسطة {interaction.user.mention}\nالحالة الأمنية: **{defense_status}**", color=discord.Color.blue(), timestamp=discord.utils.utcnow())
        embed.add_field(name="عدد الأعضاء", value=interaction.guild.member_count)
        embed.add_field(name="الرومات", value=len(interaction.guild.channels))
        embed.add_field(name="الرتب", value=len(interaction.guild.roles))
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="اختبار_الأمن", description="🚨 اختبار جاهزية أمنية")
    async def security_test(interaction: discord.Interaction):
        if not await require_control(interaction): return
        await interaction.response.send_message("🚨 **تنبيه:** يجري الآن اختبار أمني! على الأمن الاستعداد.", ephemeral=False)

    @bot.tree.command(name="حالة_الدفاع", description="🛡️ عرض/تغيير حالة الدفاع")
    async def defense_status_cmd(interaction: discord.Interaction, الحالة: str = None):
        global defense_status
        if not await require_control(interaction): return
        if الحالة:
            defense_status = الحالة
            await save_state()
            await interaction.response.send_message(f"✅ تم تحديث حالة الدفاع إلى: **{الحالة}**")
        else:
            await interaction.response.send_message(f"🛡️ حالة الدفاع الحالية: **{defense_status}**")

    # ─── قضائية ───
    @bot.tree.command(name="أمر_توقيف", description="⚖️ إصدار أمر توقيف رسمي")
    async def arrest_user(interaction: discord.Interaction, العضو: discord.Member, السبب: str):
        if not await require_control(interaction): return
        arrest_records[العضو.id] = {"name": str(العضو), "reason": السبب, "by": str(interaction.user), "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
        await save_state()
        ok, msg = await apply_jail(interaction.guild, العضو, السبب, "دائم", interaction.user)
        await interaction.response.send_message(msg, ephemeral=True)

    @bot.tree.command(name="أمر_إفراج", description="🔓 الإفراج عن موقوف")
    async def release_user(interaction: discord.Interaction, العضو: discord.Member):
        if not await require_control(interaction): return
        arrest_records.pop(العضو.id, None)
        await save_state()
        ok, msg = await remove_jail(interaction.guild, العضو)
        await interaction.response.send_message(msg, ephemeral=True)

    @bot.tree.command(name="قائمة_التوقيفات", description="📋 عرض التوقيفات النشطة")
    async def arrest_list(interaction: discord.Interaction):
        if not await require_control(interaction): return
        if not arrest_records:
            return await interaction.response.send_message("📭 لا توجد توقيفات نشطة.", ephemeral=True)
        embed = discord.Embed(title="⚖️ قائمة التوقيفات", color=discord.Color.dark_red())
        for uid, info in list(arrest_records.items())[:20]:
            embed.add_field(name=info["name"], value=f"السبب: {info['reason']}\nبواسطة: {info['by']}", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(name="إنذار_رسمي", description="⚠️ توجيه إنذار لعضو")
    async def warn_user(interaction: discord.Interaction, العضو: discord.Member, السبب: str):
        if not await require_control(interaction): return
        USER_WARNINGS.setdefault(العضو.id, []).append({"reason": السبب, "warned_by": str(interaction.user), "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")})
        await save_warnings()
        cnt = len(USER_WARNINGS[العضو.id])
        await interaction.response.send_message(f"⚠️ إنذار رسمي لـ {العضو.mention}\nالسبب: {السبب}\nعدد الإنذارات: **{cnt}**")

    @bot.tree.command(name="سجل_الإنذارات", description="📋 سجل إنذارات عضو")
    async def warn_log(interaction: discord.Interaction, العضو: discord.Member):
        if not await require_control(interaction): return
        warns = USER_WARNINGS.get(العضو.id, [])
        if not warns: return await interaction.response.send_message(f"✅ لا توجد إنذارات على {العضو.mention}.", ephemeral=True)
        embed = discord.Embed(title=f"📋 سجل: {العضو}", color=discord.Color.orange())
        for i, w in enumerate(warns, 1):
            embed.add_field(name=f"#{i} ({w['date']})", value=f"{w['reason']} - {w['warned_by']}", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True