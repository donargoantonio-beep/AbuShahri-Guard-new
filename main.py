import os, json, time, asyncio, logging, datetime
from collections import defaultdict, deque
import discord
from discord.ext import commands
from discord import app_commands
import config, extras, tickets

os.makedirs(config.LOGS_DIR, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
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
        super().__init__(
            command_prefix="!king!",
            intents=intents,
            help_command=None,
            chunk_guilds_at_startup=False,
        )

    async def setup_hook(self):
        load_state()

        async def _safe_sync():
            for attempt in range(5):
                try:
                    if config.GUILD_ID:
                        g = discord.Object(id=config.GUILD_ID)
                        self.tree.copy_global_to(guild=g)
                        await self.tree.sync(guild=g)
                    else:
                        await self.tree.sync()
                    log.info("✅ تم مزامنة الأوامر")
                    return
                except discord.HTTPException as e:
                    if e.status == 429:
                        wait = 15 * (attempt + 1)
                        log.warning("⚠️ 429 أثناء مزامنة الأوامر — انتظار %d ثانية...", wait)
                        await asyncio.sleep(wait)
                    else:
                        log.error("فشل مزامنة الأوامر: %s", e)
                        return
                except Exception as e:
                    log.error("فشل مزامنة الأوامر: %s", e)
                    return

        await _safe_sync()


bot = KingdomBot()

USER_WARNINGS = {}
saved_roles = {}
protected_users = []
protected_roles = []
deputies = []
trusted_bots = []
arrests = {}
ministers = {}
defense_status = "عادي 🟢"
NUKE_TRACKER = defaultdict(lambda: defaultdict(lambda: defaultdict(deque)))
NUKE_STRIKES = defaultdict(lambda: defaultdict(int))
RATE_LIMIT = defaultdict(lambda: defaultdict(deque))
GUILD_CACHE = defaultdict(lambda: {"channels": {}, "roles": {}})


def _r(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _w(path, data):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception as e:
        log.error("فشل حفظ %s: %s", path, e)


async def _aw(path, data):
    await asyncio.to_thread(_w, path, data)


def load_state():
    global defense_status
    raw = _r(config.WARNINGS_FILE, {})
    USER_WARNINGS.clear()
    for k, v in raw.items():
        try:
            USER_WARNINGS[int(k)] = v
        except Exception:
            pass
    st = _r(config.STATE_FILE, {})
    protected_users[:] = [int(x) for x in st.get("protected_users", [])]
    protected_roles[:] = [int(x) for x in st.get("protected_roles", [])]
    deputies[:] = [int(x) for x in st.get("deputies", [])]
    trusted_bots[:] = [int(x) for x in st.get("trusted_bots", [])]
    saved_roles.clear()
    for k, v in st.get("saved_roles", {}).items():
        try:
            saved_roles[int(k)] = v
        except Exception:
            pass
    arrests.clear()
    for k, v in st.get("arrests", {}).items():
        try:
            arrests[int(k)] = v
        except Exception:
            pass
    ministers.clear()
    for k, v in st.get("ministers", {}).items():
        try:
            ministers[int(k)] = v
        except Exception:
            pass
    defense_status = st.get("defense_status", "عادي 🟢")
    strikes = _r(config.ANTINUKE_FILE, {})
    NUKE_STRIKES.clear()
    for gid, us in strikes.items():
        try:
            for uid, c in us.items():
                NUKE_STRIKES[int(gid)][int(uid)] = c
        except Exception:
            pass
    cache = _r(config.GUILD_CACHE_FILE, {})
    GUILD_CACHE.clear()
    for gid, d in cache.items():
        try:
            GUILD_CACHE[int(gid)] = {
                "channels": {int(k): v for k, v in d.get("channels", {}).items()},
                "roles": {int(k): v for k, v in d.get("roles", {}).items()},
            }
        except Exception:
            pass


async def save_state():
    await _aw(config.STATE_FILE, {
        "protected_users": protected_users,
        "protected_roles": protected_roles,
        "deputies": deputies,
        "trusted_bots": trusted_bots,
        "saved_roles": {str(k): v for k, v in saved_roles.items()},
        "arrests": {str(k): v for k, v in arrests.items()},
        "ministers": {str(k): v for k, v in ministers.items()},
        "defense_status": defense_status,
    })


async def save_warnings():
    await _aw(config.WARNINGS_FILE, {str(k): v for k, v in USER_WARNINGS.items()})


async def save_strikes():
    await _aw(config.ANTINUKE_FILE, {
        str(g): {str(u): c for u, c in us.items()} for g, us in NUKE_STRIKES.items()
    })


async def save_cache():
    await _aw(config.GUILD_CACHE_FILE, {
        str(g): {
            "channels": {str(k): v for k, v in d["channels"].items()},
            "roles": {str(k): v for k, v in d["roles"].items()},
        }
        for g, d in GUILD_CACHE.items()
    })


def find_role(guild, cfg):
    if cfg.get("id"):
        r = guild.get_role(cfg["id"])
        if r:
            return r
    for n in cfg["names"]:
        r = discord.utils.get(guild.roles, name=n)
        if r:
            return r
    nl = [x.lower() for x in cfg["names"]]
    for r in guild.roles:
        if r.name.lower() in nl or any(x in r.name.lower() for x in nl):
            return r
    return None


def find_channel(guild, cfg, ctype="text"):
    if cfg.get("id"):
        c = guild.get_channel(cfg["id"])
        if c:
            return c
    pools = {"text": guild.text_channels, "voice": guild.voice_channels, "category": guild.categories}
    chs = pools.get(ctype, guild.channels)
    for n in cfg["names"]:
        for c in chs:
            if c.name == n:
                return c
    for n in cfg["names"]:
        for c in chs:
            if c.name.startswith(n):
                return c
    nl = [x.lower() for x in cfg["names"]]
    for c in chs:
        if any(x in c.name.lower() for x in nl):
            return c
    return None


def ch_auto(g):    return find_channel(g, config.CH_LOG_AUTO)
def ch_manual(g):  return find_channel(g, config.CH_LOG_MANUAL)
def ch_changes(g): return find_channel(g, config.CH_LOG_CHANGES)
def ch_nuke(g):    return find_channel(g, config.CH_LOG_NUKE)
def ch_leave(g):   return find_channel(g, config.CH_LOG_LEAVE)
def ch_welcome(g): return find_channel(g, config.CH_WELCOME)
def ch_review(g):  return find_channel(g, config.CH_ADMIN_REVIEW)
def ch_jail(g):    return find_channel(g, config.CH_JAIL)
def role_jail(g):  return find_role(g, config.ROLE_JAIL)


def is_owner(uid): return uid == config.BOT_OWNER_ID
def is_deputy(uid): return uid in deputies
def has_control(uid): return is_owner(uid) or is_deputy(uid)


def is_exempted(m):
    if m is None:
        return False
    uid = m.id
    if is_owner(uid) or is_deputy(uid):
        return True
    if isinstance(m, discord.Member):
        if m.guild and uid == m.guild.owner_id:
            return True
        if any(r.id in protected_roles for r in m.roles):
            return True
    if uid in protected_users:
        return True
    if getattr(m, "bot", False) and uid in trusted_bots:
        return True
    return False


async def require_control(inter):
    if has_control(inter.user.id):
        return True
    if inter.guild and inter.user.id == inter.guild.owner_id:
        return True
    await inter.response.send_message("🔒 للأعضاء المخولين فقط.\n🇸🇦〢Kingdom of Saudi Arabia", ephemeral=True)
    return False


async def require_owner(inter):
    if is_owner(inter.user.id):
        return True
    if inter.guild and inter.user.id == inter.guild.owner_id:
        return True
    await inter.response.send_message("🔒 للمالك فقط.\n🇸🇦〢Kingdom of Saudi Arabia", ephemeral=True)
    return False


def bot_can_manage(target, guild):
    me = guild.me
    if isinstance(target, discord.Member):
        if target.id == guild.owner_id:
            return False, "لا يمكن تعديل مالك السيرفر"
        if target.top_role >= me.top_role:
            return False, "رتبته أعلى أو تساوي رتبة البوت"
    if isinstance(target, discord.Role):
        if target.is_default():
            return False, "لا يمكن تعديل @everyone"
        if target >= me.top_role:
            return False, "الرتبة أعلى أو تساوي رتبة البوت"
    return True, ""


def check_rate_limit(uid, cmd):
    if cmd not in config.RATE_LIMITS:
        return True, 0
    lim = config.RATE_LIMITS[cmd]
    now = time.time()
    dq = RATE_LIMIT[uid][cmd]
    while dq and now - dq[0] > lim["window"]:
        dq.popleft()
    if len(dq) >= lim["max"]:
        return False, int(lim["window"] - (now - dq[0])) + 1
    dq.append(now)
    return True, 0


async def get_or_create_jail_ch(guild, jr):
    ch = ch_jail(guild)
    if ch is None:
        try:
            ch = await guild.create_text_channel("quarantine-zone", overwrites={
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
                jr: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
                guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True),
            })
        except discord.Forbidden:
            return None
    else:
        try:
            await ch.set_permissions(jr, view_channel=True, send_messages=True, read_message_history=True)
            await ch.set_permissions(guild.default_role, view_channel=False)
        except Exception:
            pass
    return ch


async def send_detention_report(guild, member, reason, duration="دائم", by=None):
    lc = ch_manual(guild) if by else ch_auto(guild)
    if not lc:
        lc = ch_review(guild)
    if not lc:
        return
    now = discord.utils.utcnow()
    e = discord.Embed(
        title="🏛️〢قرار توقيف رسمي",
        description="━━━━━━━━━━━━━━━━━━━━━━━━━\nصدر قرار التوقيف من إدارة المملكة\n━━━━━━━━━━━━━━━━━━━━━━━━━",
        color=discord.Color.from_rgb(139, 0, 0),
        timestamp=now,
    )
    e.set_author(name=str(member), icon_url=member.display_avatar.url)
    e.add_field(name="🚔 المتوقف", value=f"{member.mention}\n`{member.id}`", inline=False)
    e.add_field(name="⚖️ التهمة", value=f"```{reason or 'لم تُحدد'}```", inline=False)
    e.add_field(name="⏱️ المدة", value=duration, inline=True)
    e.add_field(name="📅 التاريخ", value=now.strftime("%Y-%m-%d"), inline=True)
    e.add_field(name="👮 المُنفِّذ", value=by.mention if by else "🤖 النظام", inline=False)
    e.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام العدالة")
    try:
        await lc.send(embed=e)
    except Exception:
        pass


async def apply_jail(guild, member, reason, duration="دائم", by=None):
    if is_exempted(member):
        return False, "🛡️ هذا العضو محمي."
    if not isinstance(member, discord.Member):
        return False, "❌ العضو غير موجود."
    ok, why = bot_can_manage(member, guild)
    if not ok:
        return False, f"❌ {why}"
    jr = role_jail(guild)
    if not jr:
        return False, "❌ لم أجد رتبة التوقيف (متوقف)."
    if jr >= guild.me.top_role:
        return False, "❌ رتبة التوقيف أعلى من رتبة البوت."
    try:
        if jr not in member.roles:
            saved_roles[member.id] = [r.id for r in member.roles if r != guild.default_role and r != jr]
        await get_or_create_jail_ch(guild, jr)
        await member.edit(roles=[jr], reason=reason)
        if member.voice:
            try:
                await member.move_to(None)
            except Exception:
                pass
        await save_state()
        await send_detention_report(guild, member, reason, duration, by)
        return True, "🚔 تم التوقيف بنجاح."
    except discord.Forbidden:
        return False, "❌ لا أملك صلاحية تعديل رتب هذا العضو."
    except Exception as e:
        return False, f"❌ فشل: {e}"


async def remove_jail(guild, member):
    jr = role_jail(guild)
    if jr and jr in member.roles:
        try:
            await member.remove_roles(jr)
        except Exception:
            pass
    if member.id in saved_roles:
        ids = saved_roles.pop(member.id)
        restore = [guild.get_role(i) for i in ids]
        restore = [r for r in restore if r and r < guild.me.top_role]
        if restore:
            try:
                await member.add_roles(*restore, reason="فك التوقيف")
            except Exception:
                pass
    await save_state()
    return True, "🔓 تم الإفراج عن العضو واستعادة الرتب."


def _now(): return time.time()


def _prune(dq, win):
    c = _now() - win
    while dq and dq[0] < c:
        dq.popleft()


def record_action(gid, uid, action):
    if action not in config.ANTI_NUKE_THRESHOLDS:
        return 0
    lim = config.ANTI_NUKE_THRESHOLDS[action]
    dq = NUKE_TRACKER[gid][uid][action]
    dq.append(_now())
    _prune(dq, lim["seconds"])
    return len(dq)


def is_nuke(gid, uid, action):
    if action not in config.ANTI_NUKE_THRESHOLDS:
        return False
    lim = config.ANTI_NUKE_THRESHOLDS[action]
    dq = NUKE_TRACKER[gid][uid][action]
    _prune(dq, lim["seconds"])
    return len(dq) > lim["count"]


def clear_tracker(gid, uid, action=None):
    if gid in NUKE_TRACKER and uid in NUKE_TRACKER[gid]:
        if action:
            NUKE_TRACKER[gid][uid][action].clear()
        else:
            NUKE_TRACKER[gid][uid].clear()


async def get_executor(guild, action, target_id, limit=5):
    try:
        async for e in guild.audit_logs(limit=limit, action=action):
            if e.target and e.target.id == target_id:
                if (discord.utils.utcnow() - e.created_at).total_seconds() < 15:
                    return e.user
    except Exception:
        pass
    return None


async def punish_nuker(guild, member, action, count):
    if member is None:
        return "❌ فاعل غير معروف."
    if member.id == guild.owner_id:
        return "لا يمكن معاقبة مالك السيرفر."
    if is_exempted(member):
        return "العضو محمي."
    NUKE_STRIKES[guild.id][member.id] += 1
    strikes = NUKE_STRIKES[guild.id][member.id]
    await save_strikes()
    reason = f"Anti-Nuke: {action} (المرة {strikes})"
    if config.GRADUATED_NUKE_PUNISHMENT:
        if strikes == 1:
            ok, msg = await apply_jail(guild, member, reason + " [توقيف مؤقت 24 ساعة]")
            if ok:
                extras.add_temp_action({
                    "guild_id": guild.id,
                    "user_id": member.id,
                    "type": "jail",
                    "until": time.time() + 86400,
                    "moderator": bot.user.id,
                    "reason": f"Anti-Nuke: {action}",
                })
                return f"🚔 توقيف مؤقت 24 ساعة لـ {member.mention} (نيك #1)"
            return f"❌ {msg}"
        ok, msg = await apply_jail(guild, member, reason + " [دائم]")
        return f"🚔 توقيف دائم لـ {member.mention} (نيك #{strikes})" if ok else f"❌ {msg}"
    ok, msg = await apply_jail(guild, member, reason)
    return msg


async def handle_nuke(guild, member, action, target_desc, restore_func=None):
    if not config.ANTI_NUKE_ENABLED or member is None:
        return
    if member.bot and member.id in trusted_bots:
        return
    if is_exempted(member):
        return
    count = record_action(guild.id, member.id, action)
    if not is_nuke(guild.id, member.id, action):
        return
    log.warning("NUKE: %s — %s x%d", member, action, count)
    if restore_func and getattr(config, "ANTINUKE_AUTO_RESTORE", False):
        try:
            await restore_func()
        except Exception as e:
            log.exception("فشل الاسترجاع: %s", e)
    punishment = await punish_nuker(guild, member, action, count)
    names = {
        "channel_delete": "🗑️ حذف روم", "channel_create": "➕ إنشاء روم",
        "channel_update": "✏️ تعديل روم", "role_delete": "🗑️ حذف رتبة",
        "role_create": "➕ إنشاء رتبة", "role_update": "✏️ تعديل رتبة",
        "ban": "🔨 حظر جماعي", "kick": "👞 طرد جماعي",
        "bot_add": "🤖 إضافة بوت", "webhook_create": "🔗 Webhook",
    }
    e = discord.Embed(
        title="🚨 محاولة تخريب",
        description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم كشف نشاط تخريبي وصدّه**\n━━━━━━━━━━━━━━━━━━━━━━━━━",
        color=discord.Color.from_rgb(139, 0, 0),
        timestamp=discord.utils.utcnow(),
    )
    e.set_author(name=str(member), icon_url=member.display_avatar.url)
    e.add_field(name="👤 المخرب", value=f"{member.mention}\n`{member.id}`", inline=False)
    e.add_field(name="⚔️ العملية", value=names.get(action, action), inline=True)
    e.add_field(name="📊 العدد", value=f"**{count}** / {config.ANTI_NUKE_THRESHOLDS[action]['seconds']}ث", inline=True)
    e.add_field(name="🎯 الهدف", value=target_desc[:500], inline=False)
    e.add_field(name="🔨 العقوبة", value=punishment, inline=False)
    e.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام الحماية")
    lc = ch_nuke(guild) or ch_review(guild)
    if lc:
        try:
            await lc.send(embed=e)
        except Exception:
            pass
    clear_tracker(guild.id, member.id, action)


def _bmeta(): return _r(config.BACKUP_FILE, {"names": [], "icons": [], "banners": []})
def _bsave(m): _w(config.BACKUP_FILE, m)


def _push(lst, v, n):
    if v in lst:
        lst.remove(v)
    lst.insert(0, v)
    del lst[n:]


def backup_guild_name(guild):
    if not config.BACKUP_ENABLED:
        return
    m = _bmeta()
    _push(m["names"], guild.name, 10)
    _bsave(m)


async def restore_guild_name(guild):
    m = _bmeta()
    if len(m["names"]) < 2:
        return False, "❌ لا يوجد اسم قديم."
    try:
        await guild.edit(name=m["names"][1], reason="استرجاع الاسم")
        return True, f"✅ استُرجع الاسم: {m['names'][1]}"
    except Exception as e:
        return False, f"❌ {e}"


async def backup_guild_icon(guild):
    if not config.BACKUP_ENABLED or not guild.icon:
        return
    try:
        fn = f"{guild.id}_{int(_now())}.png"
        fp = os.path.join(config.ICONS_DIR, fn)
        async with bot.http._HTTPClient__session.get(guild.icon.url) as r:
            if r.status == 200:
                with open(fp, "wb") as f:
                    f.write(await r.read())
        m = _bmeta()
        _push(m["icons"], {"url": guild.icon.url, "file": fn, "ts": int(_now())}, config.BACKUP_MAX_ICONS)
        m["icons"] = m["icons"][:config.BACKUP_MAX_ICONS]
        _bsave(m)
    except Exception as e:
        log.warning("فشل حفظ الأيقونة: %s", e)


async def restore_guild_icon(guild):
    m = _bmeta()
    if len(m["icons"]) < 2:
        return False, "❌ لا توجد أيقونة قديمة."
    fp = os.path.join(config.ICONS_DIR, m["icons"][1]["file"])
    if not os.path.exists(fp):
        return False, "❌ ملف الأيقونة غير موجود."
    try:
        with open(fp, "rb") as f:
            await guild.edit(icon=f.read(), reason="استرجاع")
        return True, "✅ استُرجعت الأيقونة."
    except Exception as e:
        return False, f"❌ {e}"


async def backup_guild_banner(guild):
    if not config.BACKUP_ENABLED or not guild.banner:
        return
    try:
        fn = f"{guild.id}_{int(_now())}.png"
        fp = os.path.join(config.BANNERS_DIR, fn)
        async with bot.http._HTTPClient__session.get(guild.banner.url) as r:
            if r.status == 200:
                with open(fp, "wb") as f:
                    f.write(await r.read())
        m = _bmeta()
        _push(m["banners"], {"url": guild.banner.url, "file": fn, "ts": int(_now())}, config.BACKUP_MAX_BANNERS)
        m["banners"] = m["banners"][:config.BACKUP_MAX_BANNERS]
        _bsave(m)
    except Exception as e:
        log.warning("فشل حفظ البانر: %s", e)


async def restore_guild_banner(guild):
    m = _bmeta()
    if len(m["banners"]) < 2:
        return False, "❌ لا يوجد بانر قديم."
    fp = os.path.join(config.BANNERS_DIR, m["banners"][1]["file"])
    if not os.path.exists(fp):
        return False, "❌ ملف البانر غير موجود."
    try:
        with open(fp, "rb") as f:
            await guild.edit(banner=f.read(), reason="استرجاع")
        return True, "✅ استُرجع البانر."
    except Exception as e:
        return False, f"❌ {e}"


def snap_ch(ch):
    base = {"name": ch.name, "position": ch.position, "category_id": ch.category_id}
    ow = {}
    for tgt, o in ch.overwrites.items():
        a, d = o.pair()
        ow[str(tgt.id)] = {"type": "role" if isinstance(tgt, discord.Role) else "member",
                           "allow": a.value, "deny": d.value}
    base["overwrites"] = ow
    if isinstance(ch, discord.TextChannel):
        base.update({"kind": "text", "topic": ch.topic, "nsfw": ch.nsfw, "slowmode": ch.slowmode_delay})
    elif isinstance(ch, discord.VoiceChannel):
        base.update({"kind": "voice", "bitrate": ch.bitrate, "user_limit": ch.user_limit})
    elif isinstance(ch, discord.CategoryChannel):
        base["kind"] = "category"
    elif isinstance(ch, discord.StageChannel):
        base["kind"] = "stage"
    else:
        base["kind"] = "unknown"
    return base


def snap_role(r):
    return {"name": r.name, "color": r.color.value, "permissions": r.permissions.value,
            "position": r.position, "hoist": r.hoist, "mentionable": r.mentionable,
            "unicode_emoji": r.unicode_emoji}


def rebuild_ow(guild, data):
    out = {}
    for tid, o in data.items():
        tgt = guild.get_role(int(tid)) if o["type"] == "role" else guild.get_member(int(tid))
        if tgt:
            out[tgt] = discord.PermissionOverwrite.from_pair(
                discord.Permissions(o["allow"]), discord.Permissions(o["deny"]))
    return out


async def cache_full_guild(guild):
    GUILD_CACHE[guild.id] = {
        "channels": {c.id: snap_ch(c) for c in guild.channels},
        "roles": {r.id: snap_role(r) for r in guild.roles if not r.is_default() and not r.managed},
    }
    await save_cache()


async def restore_channel(guild, ch_id):
    cache = GUILD_CACHE.get(guild.id)
    if not cache or ch_id not in cache["channels"]:
        return None
    d = cache["channels"][ch_id]
    cat = guild.get_channel(d.get("category_id")) if d.get("category_id") else None
    if cat and not isinstance(cat, discord.CategoryChannel):
        cat = None
    try:
        ow = rebuild_ow(guild, d.get("overwrites", {}))
        k = d.get("kind")
        if k == "text":
            nc = await guild.create_text_channel(name=d["name"], category=cat, position=d["position"],
                topic=d.get("topic"), nsfw=d.get("nsfw", False), slowmode_delay=d.get("slowmode", 0),
                overwrites=ow, reason="Anti-Nuke")
        elif k == "voice":
            nc = await guild.create_voice_channel(name=d["name"], category=cat, position=d["position"],
                bitrate=d.get("bitrate", 64000), user_limit=d.get("user_limit", 0), overwrites=ow, reason="Anti-Nuke")
        elif k == "category":
            nc = await guild.create_category(name=d["name"], position=d["position"], overwrites=ow, reason="Anti-Nuke")
        elif k == "stage":
            nc = await guild.create_stage_channel(name=d["name"], category=cat, position=d["position"],
                overwrites=ow, reason="Anti-Nuke")
        else:
            return None
        cache["channels"][nc.id] = snap_ch(nc)
        del cache["channels"][ch_id]
        await save_cache()
        return nc
    except Exception as e:
        log.exception("فشل استرجاع الروم: %s", e)
        return None


async def restore_role(guild, role_id):
    cache = GUILD_CACHE.get(guild.id)
    if not cache or role_id not in cache["roles"]:
        return None
    d = cache["roles"][role_id]
    try:
        nr = await guild.create_role(name=d["name"], color=discord.Color(d.get("color", 0)),
            permissions=discord.Permissions(d.get("permissions", 0)),
            hoist=d.get("hoist", False), mentionable=d.get("mentionable", False),
            unicode_emoji=d.get("unicode_emoji"), reason="Anti-Nuke")
        try:
            await nr.edit(position=d.get("position", nr.position))
        except Exception:
            pass
        cache["roles"][nr.id] = snap_role(nr)
        del cache["roles"][role_id]
        await save_cache()
        return nr
    except Exception as e:
        log.exception("فشل استرجاع الرتبة: %s", e)
        return None


@bot.event
async def on_guild_channel_delete(channel):
    guild = channel.guild
    await asyncio.sleep(0.7)
    cached = GUILD_CACHE.get(guild.id, {}).get("channels", {}).get(channel.id, snap_ch(channel))
    GUILD_CACHE[guild.id]["channels"][channel.id] = cached
    await save_cache()
    ex = await get_executor(guild, discord.AuditLogAction.channel_delete, channel.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if getattr(config, "ANTINUKE_AUTO_RESTORE", False):
        await restore_channel(guild, channel.id)
    if ex:
        lc = ch_changes(guild)
        if lc:
            e = discord.Embed(title="🗑️ حذف روم",
                description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم حذف روم من السيرفر**\n━━━━━━━━━━━━━━━━━━━━━━━━━",
                color=discord.Color.from_rgb(139, 0, 0), timestamp=discord.utils.utcnow())
            e.add_field(name="📍 الروم", value=f"`{channel.name}`", inline=False)
            e.add_field(name="👮 بواسطة", value=ex.mention, inline=True)
            e.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق التعديلات")
            try:
                await lc.send(embed=e)
            except Exception:
                pass
        await handle_nuke(guild, ex, "channel_delete", f"{channel.name} ({channel.id})")


@bot.event
async def on_guild_channel_create(channel):
    guild = channel.guild
    GUILD_CACHE[guild.id]["channels"][channel.id] = snap_ch(channel)
    await save_cache()
    await asyncio.sleep(0.5)
    ex = await get_executor(guild, discord.AuditLogAction.channel_create, channel.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if ex:
        async def del_it():
            try:
                await channel.delete(reason="Anti-Nuke: حذف روم منشأ")
            except Exception:
                pass
        await handle_nuke(guild, ex, "channel_create", f"{channel.name} ({channel.id})", restore_func=del_it)


@bot.event
async def on_guild_channel_update(before, after):
    guild = after.guild
    GUILD_CACHE[guild.id]["channels"][after.id] = snap_ch(after)
    await save_cache()
    await asyncio.sleep(0.5)
    ex = await get_executor(guild, discord.AuditLogAction.channel_update, after.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if ex:
        await handle_nuke(guild, ex, "channel_update", after.name)


@bot.event
async def on_guild_role_delete(role):
    guild = role.guild
    if role.is_default() or role.managed:
        return
    GUILD_CACHE[guild.id]["roles"][role.id] = snap_role(role)
    await save_cache()
    await asyncio.sleep(0.7)
    ex = await get_executor(guild, discord.AuditLogAction.role_delete, role.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if getattr(config, "ANTINUKE_AUTO_RESTORE", False):
        await restore_role(guild, role.id)
    if ex:
        await handle_nuke(guild, ex, "role_delete", role.name)


@bot.event
async def on_guild_role_create(role):
    guild = role.guild
    if role.managed:
        return
    GUILD_CACHE[guild.id]["roles"][role.id] = snap_role(role)
    await save_cache()
    await asyncio.sleep(0.5)
    ex = await get_executor(guild, discord.AuditLogAction.role_create, role.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if ex:
        async def del_it():
            try:
                await role.delete(reason="Anti-Nuke: حذف رتبة منشأة")
            except Exception:
                pass
        await handle_nuke(guild, ex, "role_create", role.name, restore_func=del_it)


@bot.event
async def on_guild_role_update(before, after):
    guild = after.guild
    if after.is_default() or after.managed:
        return
    if before.permissions != after.permissions and after.id in protected_roles:
        try:
            await after.edit(permissions=before.permissions, reason="Anti-Nuke: رتبة محمية")
        except Exception:
            pass
    GUILD_CACHE[guild.id]["roles"][after.id] = snap_role(after)
    await save_cache()
    await asyncio.sleep(0.5)
    ex = await get_executor(guild, discord.AuditLogAction.role_update, after.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if ex:
        await handle_nuke(guild, ex, "role_update", after.name)


@bot.event
async def on_member_ban(guild, user):
    await asyncio.sleep(0.7)
    ex = await get_executor(guild, discord.AuditLogAction.ban, user.id)
    if ex and (ex.id == bot.user.id or is_exempted(ex)):
        return
    if not ex:
        return
    protected_target = (user.id == config.BOT_OWNER_ID or user.id in deputies
                        or user.id in protected_users or user.id == guild.owner_id)
    async def unban_it():
        try:
            await guild.unban(user, reason="Anti-Nuke: إلغاء حظر")
        except Exception:
            pass
    if protected_target:
        await unban_it()
        await apply_jail(guild, ex, f"حظر عضو محمي: {user}", by=None)
        return
    await handle_nuke(guild, ex, "ban", f"{user} ({user.id})", restore_func=unban_it)


@bot.event
async def on_member_remove(member):
    guild = member.guild
    await asyncio.sleep(1.0)
    ex = await get_executor(guild, discord.AuditLogAction.kick, member.id)
    if ex:
        if ex.id == bot.user.id or is_exempted(ex):
            return
        protected_target = (member.id == config.BOT_OWNER_ID or member.id in deputies
                            or member.id in protected_users or member.id == guild.owner_id)
        if protected_target:
            await apply_jail(guild, ex, f"طرد عضو محمي: {member}", by=None)
            return
        await handle_nuke(guild, ex, "kick", f"{member} ({member.id})")
        return
    lc = ch_leave(guild)
    if lc:
        e = discord.Embed(title="📤 عضو غادر المملكة",
            description=f"━━━━━━━━━━━━━━━━━━━━━━━━━\n\n**{member}** غادر السيرفر\n\n━━━━━━━━━━━━━━━━━━━━━━━━━",
            color=discord.Color.from_rgb(139, 0, 0), timestamp=discord.utils.utcnow())
        e.set_author(name=str(member), icon_url=member.display_avatar.url)
        e.add_field(name="👤 العضو", value=f"{member.mention}\n`{member.id}`", inline=False)
        e.add_field(name="📊 الأعضاء الآن", value=f"**{guild.member_count}**", inline=True)
        e.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — لوق الخروج")
        try:
            await lc.send(embed=e)
        except Exception:
            pass


@bot.event
async def on_audit_log_entry_create(entry):
    guild = entry.guild
    if entry.action == discord.AuditLogAction.bot_add:
        t = entry.target
        if not isinstance(t, discord.Member) or is_exempted(entry.user):
            return
        if t.id not in trusted_bots:
            try:
                await t.kick(reason="Anti-Nuke: بوت غير موثوق")
            except Exception:
                pass
            await handle_nuke(guild, entry.user, "bot_add", f"{t} ({t.id})")
    elif entry.action == discord.AuditLogAction.webhook_create:
        if is_exempted(entry.user):
            return
        await handle_nuke(guild, entry.user, "webhook_create", f"في {entry.target}")


@bot.event
async def on_guild_update(before, after):
    guild = after
    if before.name != after.name:
        await asyncio.sleep(1)
        ex = await get_executor(guild, discord.AuditLogAction.guild_update, guild.id)
        if ex and not is_exempted(ex) and ex.id != bot.user.id:
            if getattr(config, "ANTINUKE_AUTO_RESTORE", False):
                await restore_guild_name(guild)
    if before.icon != after.icon:
        await asyncio.sleep(1)
        ex = await get_executor(guild, discord.AuditLogAction.guild_update, guild.id)
        if ex and not is_exempted(ex) and ex.id != bot.user.id:
            if getattr(config, "ANTINUKE_AUTO_RESTORE", False):
                await restore_guild_icon(guild)
    if before.banner != after.banner:
        await asyncio.sleep(1)
        ex = await get_executor(guild, discord.AuditLogAction.guild_update, guild.id)
        if ex and not is_exempted(ex) and ex.id != bot.user.id:
            if getattr(config, "ANTINUKE_AUTO_RESTORE", False):
                await restore_guild_banner(guild)


@bot.event
async def on_member_join(member):
    guild = member.guild
    try:
        e = discord.Embed(
            title="🇸🇦〢Kingdom of Saudi Arabia",
            description=f"━━━━━━━━━━━━━━━━━━━━━━━━━\n\n**أهلاً وسهلاً بك في المملكة! 🎉**\n\nالقوانين:\n\n{config.RULES_TEXT}\n\n━━━━━━━━━━━━━━━━━━━━━━━━━",
            color=discord.Color.from_rgb(0, 122, 61),
        )
        e.set_footer(text="🇸🇦 نتشرف بانضمامك إلينا")
        await member.send(embed=e)
    except Exception:
        pass


@bot.event
async def on_member_update(before, after):
    if before.roles != after.roles and is_exempted(after) and after.id != bot.user.id:
        jr = role_jail(after.guild)
        removed = [r for r in before.roles if r not in after.roles
                   and r != after.guild.default_role and r != jr]
        if removed:
            await asyncio.sleep(0.5)
            ex = await get_executor(after.guild, discord.AuditLogAction.member_role_update, after.id)
            if ex and not is_exempted(ex) and ex.id != bot.user.id:
                try:
                    await after.add_roles(*removed, reason="حماية: استرجاع رتب")
                except Exception:
                    pass
                await apply_jail(after.guild, ex, f"سحب رتب من محمي: {after}")
    if before.timed_out_until != after.timed_out_until and is_exempted(after) and after.timed_out_until:
        if after.timed_out_until > discord.utils.utcnow():
            await asyncio.sleep(0.5)
            ex = await get_executor(after.guild, discord.AuditLogAction.member_update, after.id)
            if ex and not is_exempted(ex) and ex.id != bot.user.id:
                try:
                    await after.timeout(None, reason="حماية: إزالة تايم آوت")
                except Exception:
                    pass
                await apply_jail(after.guild, ex, f"تايم آوت لمحمي: {after}")
    if before.roles != after.roles and config.ROLE_NOTIFY_ENABLED and after.id != bot.user.id:
        added = [r for r in after.roles if r not in before.roles
                 and r.name not in config.ROLE_NOTIFY_IGNORE and r != after.guild.default_role]
        if added:
            text = "\n".join(f"• {r.mention}" for r in added)
            try:
                await after.send(
                    f"🎖️ **رتبة جديدة!**\n━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"📍 **السيرفر:** {after.guild.name}\n\n✨ **تم منحك:**\n{text}\n\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━\n🇸🇦〢Kingdom of Saudi Arabia"
                )
            except Exception:
                pass


@bot.event
async def on_message_delete(message):
    if message.author.bot or not message.guild:
        return
    lc = ch_changes(message.guild)
    if not lc:
        return
    e = discord.Embed(title="🗑️ حذف رسالة", color=discord.Color.from_rgb(139, 0, 0), timestamp=discord.utils.utcnow())
    e.set_author(name=str(message.author), icon_url=message.author.display_avatar.url)
    e.add_field(name="👤 صاحب الرسالة", value=f"{message.author.mention}\n`{message.author.id}`", inline=False)
    e.add_field(name="📍 الروم", value=message.channel.mention, inline=True)
    e.add_field(name="💬 المحتوى", value=f"```{(message.content or 'بدون نص')[:1000]}```", inline=False)
    try:
        await lc.send(embed=e)
    except Exception:
        pass


@bot.event
async def on_message(message):
    if message.author.bot or not message.guild:
        return
    await extras.process_message(bot, message)
    await bot.process_commands(message)


@bot.event
async def on_voice_state_update(member, before, after):
    if bot.user is None:
        return
    if member.id != bot.user.id:
        return
    try:
        if before.channel is not None and after.channel is None:
            log.warning("🔌 البوت خرج من الروم الصوتي: %s", before.channel.name)
        elif before.channel is None and after.channel is not None:
            log.info("🔊 البوت دخل الروم الصوتي: %s", after.channel.name)
        elif before.channel is not None and after.channel is not None and before.channel.id != after.channel.id:
            log.info("🔁 البوت انتقل من %s إلى %s", before.channel.name, after.channel.name)
    except Exception:
        pass


SHARED = {
    "USER_WARNINGS": USER_WARNINGS,
    "save_warnings": save_warnings,
    "check_rate_limit": check_rate_limit,
    "require_control": require_control,
    "apply_jail": apply_jail,
    "remove_jail": remove_jail,
    "is_exempted": is_exempted,
    "get_ch_admin_review": ch_review,
    "get_ch_welcome": ch_welcome,
    "cache_full_guild": cache_full_guild,
    "backup_guild_name": backup_guild_name,
    "backup_guild_icon": backup_guild_icon,
    "backup_guild_banner": backup_guild_banner,
}
extras.load_extras(bot, SHARED)
tickets.setup(bot, SHARED)


@bot.tree.command(name="تفتيش_المملكة", description="🛡️ تفتيش أمني شامل")
async def inspect_kingdom(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    e = discord.Embed(title="🛡️ تقرير تفتيش المملكة",
        description=f"بواسطة {interaction.user.mention}\nالحالة: **{defense_status}**",
        color=discord.Color.blue(), timestamp=discord.utils.utcnow())
    e.add_field(name="الأعضاء", value=str(interaction.guild.member_count))
    e.add_field(name="الرومات", value=str(len(interaction.guild.channels)))
    e.add_field(name="التوقيفات", value=str(len(arrests)))
    await interaction.response.send_message(embed=e)


@bot.tree.command(name="اختبار_الأمن", description="🚨 اختبار جاهزية")
async def security_test(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    await interaction.response.send_message(f"🚨 **تنبيه:** يجري الآن اختبار أمني بواسطة {interaction.user.mention}!")


@bot.tree.command(name="حالة_الدفاع", description="⚔️ عرض/تغيير حالة الدفاع")
async def defense_cmd(interaction: discord.Interaction, الحالة: str = None):
    global defense_status
    if not await require_control(interaction):
        return
    if الحالة:
        defense_status = الحالة
        await save_state()
        await interaction.response.send_message(f"✅ حالة الدفاع: **{الحالة}**")
    else:
        await interaction.response.send_message(f"🛡️ الحالة: **{defense_status}**")


@bot.tree.command(name="أمر_توقيف", description="⚖️ أمر توقيف رسمي")
async def arrest_cmd(interaction: discord.Interaction, العضو: discord.Member, السبب: str):
    if not await require_control(interaction):
        return
    ok, msg = await apply_jail(interaction.guild, العضو, السبب, "دائم", interaction.user)
    if ok:
        arrests[العضو.id] = {"name": str(العضو), "reason": السبب, "by": str(interaction.user),
                             "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")}
        await save_state()
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="أمر_إفراج", description="🔓 الإفراج عن موقوف")
async def release_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_control(interaction):
        return
    ok, msg = await remove_jail(interaction.guild, العضو)
    arrests.pop(العضو.id, None)
    await save_state()
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="قائمة_التوقيفات", description="📋 التوقيفات النشطة")
async def arrest_list_cmd(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    if not arrests:
        return await interaction.response.send_message("📭 لا توجد توقيفات.", ephemeral=True)
    e = discord.Embed(title="⚖️ قائمة التوقيفات", color=discord.Color.dark_red())
    for uid, info in arrests.items():
        e.add_field(name=info["name"], value=f"السبب: {info['reason']}\nبواسطة: {info['by']}", inline=False)
    await interaction.response.send_message(embed=e, ephemeral=True)


@bot.tree.command(name="إنذار_رسمي", description="⚠️ إنذار لعضو")
async def warn_cmd(interaction: discord.Interaction, العضو: discord.Member, السبب: str):
    if not await require_control(interaction):
        return
    USER_WARNINGS.setdefault(العضو.id, []).append({
        "reason": السبب, "by": str(interaction.user),
        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")})
    await save_warnings()
    await interaction.response.send_message(
        f"⚠️ إنذار رسمي لـ {العضو.mention}\nالسبب: {السبب}\nالعدد: **{len(USER_WARNINGS[العضو.id])}**")


@bot.tree.command(name="سجل_الإنذارات", description="📋 سجل إنذارات")
async def warn_log_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_control(interaction):
        return
    ws = USER_WARNINGS.get(العضو.id, [])
    if not ws:
        return await interaction.response.send_message("✅ لا توجد إنذارات.", ephemeral=True)
    e = discord.Embed(title=f"📋 سجل: {العضو}", color=discord.Color.orange())
    for i, w in enumerate(ws, 1):
        e.add_field(name=f"#{i} ({w['date']})", value=f"{w['reason']} - {w['by']}", inline=False)
    await interaction.response.send_message(embed=e, ephemeral=True)


@bot.tree.command(name="محو_السجل", description="🧹 محو سجل الإنذارات")
async def clear_warns_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_control(interaction):
        return
    USER_WARNINGS.pop(العضو.id, None)
    await save_warnings()
    await interaction.response.send_message(f"🧹 تم محو سجل {العضو.mention}.")


@bot.tree.command(name="تعيين_وزير", description="👑 تعيين وزير")
async def appoint_min_cmd(interaction: discord.Interaction, العضو: discord.Member, الوزارة: str):
    if not await require_control(interaction):
        return
    ministers[العضو.id] = {"name": str(العضو), "ministry": الوزارة}
    await save_state()
    await interaction.response.send_message(f"👑 تم تعيين {العضو.mention} وزيراً لـ **{الوزارة}**.")


@bot.tree.command(name="إقالة_وزير", description="👑 إقالة وزير")
async def dismiss_min_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_control(interaction):
        return
    if ministers.pop(العضو.id, None):
        await save_state()
        await interaction.response.send_message(f"👑 تمت إقالة {العضو.mention}.")
    else:
        await interaction.response.send_message("⚠️ ليس وزيراً.", ephemeral=True)


@bot.tree.command(name="حماية_مواطن", description="🛡️ حماية عضو")
async def protect_user_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_control(interaction):
        return
    if العضو.id not in protected_users:
        protected_users.append(العضو.id)
        await save_state()
    await interaction.response.send_message(f"🛡️ تمت حماية {العضو.mention}.")


@bot.tree.command(name="إلغاء_حماية_مواطن", description="🔓 إلغاء الحماية")
async def unprotect_user_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_control(interaction):
        return
    if العضو.id in protected_users:
        protected_users.remove(العضو.id)
        await save_state()
    await interaction.response.send_message(f"🔓 تم إلغاء حماية {العضو.mention}.")


@bot.tree.command(name="حماية_رتبة", description="🛡️ حماية رتبة")
async def protect_role_cmd(interaction: discord.Interaction, الرتبة: discord.Role):
    if not await require_control(interaction):
        return
    if الرتبة.id not in protected_roles:
        protected_roles.append(الرتبة.id)
        await save_state()
    await interaction.response.send_message(f"🛡️ تمت حماية الرتبة {الرتبة.mention}.")


@bot.tree.command(name="إلغاء_حماية_رتبة", description="🔓 إلغاء حماية رتبة")
async def unprotect_role_cmd(interaction: discord.Interaction, الرتبة: discord.Role):
    if not await require_control(interaction):
        return
    if الرتبة.id in protected_roles:
        protected_roles.remove(الرتبة.id)
        await save_state()
    await interaction.response.send_message(f"🔓 تم إلغاء حماية الرتبة {الرتبة.mention}.")


@bot.tree.command(name="لوحة_الحماية", description="🛡️ لوحة الحماية")
async def protection_panel(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    ut = "\n".join(f"<@{u}>" for u in protected_users) or "لا يوجد"
    rt = "\n".join(f"<@&{r}>" for r in protected_roles) or "لا يوجد"
    e = discord.Embed(title="🛡️ لوحة الحماية", color=discord.Color.blue())
    e.add_field(name="المواطنون المحميون", value=ut[:1024], inline=False)
    e.add_field(name="الرتب المحمية", value=rt[:1024], inline=False)
    await interaction.response.send_message(embed=e, ephemeral=True)


@bot.tree.command(name="حفظ_المملكة", description="💾 حفظ بيانات المملكة")
async def save_kingdom_cmd(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    await cache_full_guild(interaction.guild)
    backup_guild_name(interaction.guild)
    await backup_guild_icon(interaction.guild)
    await backup_guild_banner(interaction.guild)
    await save_state()
    await interaction.response.send_message("💾 تم حفظ نسخة كاملة.", ephemeral=True)


@bot.tree.command(name="استرجاع_اسم_المملكة", description="📜 استرجاع الاسم")
async def restore_name_cmd(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    _, msg = await restore_guild_name(interaction.guild)
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="استرجاع_شعار_المملكة", description="🖼️ استرجاع الشعار")
async def restore_logo_cmd(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    _, msg = await restore_guild_icon(interaction.guild)
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="استرجاع_راية_المملكة", description="🚩 استرجاع الراية")
async def restore_flag_cmd(interaction: discord.Interaction):
    if not await require_control(interaction):
        return
    _, msg = await restore_guild_banner(interaction.guild)
    await interaction.response.send_message(msg, ephemeral=True)


@bot.tree.command(name="تنظيف", description="🧹 حذف رسائل")
@app_commands.default_permissions(manage_messages=True)
async def purge_cmd(interaction: discord.Interaction, العدد: int):
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=min(العدد, 100))
    await interaction.followup.send(f"🧹 تم حذف **{len(deleted)}** رسالة.", ephemeral=True)


@bot.tree.command(name="بيان_رسمي", description="📢 بيان رسمي")
async def statement_cmd(interaction: discord.Interaction, العنوان: str, المحتوى: str):
    if not await require_control(interaction):
        return
    e = discord.Embed(title=f"📢 {العنوان}", description=المحتوى,
        color=discord.Color.dark_gold(), timestamp=discord.utils.utcnow())
    e.set_footer(text=f"بيان رسمي من {interaction.guild.name}")
    await interaction.response.send_message(embed=e)


@bot.tree.command(name="إرسال", description="📨 إرسال رسالة لقناة")
async def send_cmd(interaction: discord.Interaction, القناة: discord.TextChannel, النص: str):
    if not await require_control(interaction):
        return
    await القناة.send(النص)
    await interaction.response.send_message(f"✅ تم الإرسال إلى {القناة.mention}.", ephemeral=True)


@bot.tree.command(name="رسالة_خاصة", description="📩 رسالة خاصة لعضو")
async def dm_cmd(interaction: discord.Interaction, العضو: discord.Member, النص: str):
    if not await require_control(interaction):
        return
    try:
        await العضو.send(f"📩 **رسالة رسمية من {interaction.guild.name}:**\n{النص}")
        await interaction.response.send_message("✅ تم الإرسال.", ephemeral=True)
    except Exception:
        await interaction.response.send_message("❌ خاص العضو مغلق.", ephemeral=True)


@bot.tree.command(name="المالك", description="👑 برقية رسمية ببيانات مالك البوت")
async def owner_cmd(interaction: discord.Interaction):
    await interaction.response.defer()

    owner_id = config.OWNER_ID
    target = None

    if interaction.guild:
        target = interaction.guild.get_member(owner_id)

    if not target:
        target = bot.get_user(owner_id)

    if not target:
        try:
            target = await bot.fetch_user(owner_id)
        except Exception:
            target = None

    if not target:
        return await interaction.followup.send(
            "❌ لم يتم العثور على حساب مالك البوت.", ephemeral=True
        )

    display_name = target.display_name if hasattr(target, "display_name") else target.name
    username = target.name
    avatar_url = (
        target.display_avatar.url
        if hasattr(target, "display_avatar")
        else (target.avatar.url if getattr(target, "avatar", None) else None)
    )

    embed = discord.Embed(
        title="👑 برقية ملكية رسمية",
        description=(
            "━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "📜 **بيانات مالك البوت**\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━━"
        ),
        color=discord.Color.from_rgb(0, 122, 61),
        timestamp=discord.utils.utcnow(),
    )

    if avatar_url:
        embed.set_author(name=display_name, icon_url=avatar_url)
        embed.set_thumbnail(url=avatar_url)

    embed.add_field(name="👤 الاسم المعروض", value=f"`{display_name}`", inline=False)
    embed.add_field(name="🔖 اسم المستخدم (اليوزر)", value=f"`@{username}`", inline=True)
    embed.add_field(name="🆔 الآيدي", value=f"`{owner_id}`", inline=True)
    embed.add_field(name="📩 المنشن", value=f"<@{owner_id}>", inline=False)
    embed.set_footer(text="🇸🇦 || Kingdom of Saudi Arabia — برقية ملكية")

    await interaction.followup.send(embed=embed)


@bot.tree.command(name="دخول_صوتي", description="🔊 إدخال البوت إلى روم صوتي محدد")
@app_commands.describe(الروم="الروم الصوتي الذي تريد إدخال البوت فيه")
async def voice_join_cmd(interaction: discord.Interaction, الروم: discord.VoiceChannel):
    if not await require_control(interaction):
        return

    await interaction.response.defer(ephemeral=True)

    me = interaction.guild.me
    perms = الروم.permissions_for(me)

    if not perms.view_channel or not perms.connect:
        return await interaction.followup.send(
            f"❌ لا أملك صلاحية **View Channel / Connect** في {الروم.mention}.",
            ephemeral=True,
        )

    if not perms.speak:
        return await interaction.followup.send(
            f"❌ لا أملك صلاحية **Speak** في {الروم.mention}.",
            ephemeral=True,
        )

    vc = interaction.guild.voice_client
    try:
        if vc is not None:
            if vc.channel and vc.channel.id == الروم.id:
                return await interaction.followup.send(
                    f"ℹ️ البوت متواجد بالفعل في {الروم.mention}.",
                    ephemeral=True,
                )
            await vc.move_to(الروم)
        else:
            await الروم.connect(self_deaf=True, timeout=30.0)

        await interaction.followup.send(
            f"🔊 تم إدخال البوت إلى الروم الصوتي: {الروم.mention}",
            ephemeral=True,
        )
    except discord.Forbidden:
        await interaction.followup.send(
            "❌ لا أملك صلاحية الاتصال بهذا الروم الصوتي.",
            ephemeral=True,
        )
    except Exception as e:
        await interaction.followup.send(f"❌ فشل الدخول: `{e}`", ephemeral=True)


@bot.tree.command(name="خروج_صوتي", description="🔇 إخراج البوت من الروم الصوتي الحالي")
async def voice_leave_cmd(interaction: discord.Interaction):
    if not await require_control(interaction):
        return

    vc = interaction.guild.voice_client
    if vc is None:
        return await interaction.response.send_message(
            "⚠️ البوت غير متصل بأي روم صوتي حالياً.", ephemeral=True
        )

    try:
        await vc.disconnect(force=True)
        await interaction.response.send_message(
            "🔇 تم إخراج البوت من الروم الصوتي.", ephemeral=True
        )
    except Exception as e:
        await interaction.response.send_message(f"❌ فشل الإخراج: `{e}`", ephemeral=True)


@bot.tree.command(name="تعيين_نائب", description="👑 تعيين نائب")
async def deputy_cmd(interaction: discord.Interaction, العضو: discord.Member):
    if not await require_owner(interaction):
        return
    if العضو.id not in deputies:
        deputies.append(العضو.id)
        await save_state()
    await interaction.response.send_message(f"👑 تم تعيين {العضو.mention} نائباً.")


@bot.event
async def on_ready():
    log.info(f"🤖 البوت جاهز: {bot.user}")
    await asyncio.sleep(3)
    for g in bot.guilds:
        if not GUILD_CACHE.get(g.id, {}).get("channels"):
            try:
                await cache_full_guild(g)
                backup_guild_name(g)
                await backup_guild_icon(g)
                await backup_guild_banner(g)
                await asyncio.sleep(2)
            except Exception as e:
                log.warning("فشل التخزين الأولي: %s", e)


if __name__ == "__main__":
    if not config.TOKEN:
        print("❌ لم يتم وضع DISCORD_TOKEN في متغيرات البيئة")
    else:
        bot.run(config.TOKEN)