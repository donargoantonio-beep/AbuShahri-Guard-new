import os, re, io, json, time, asyncio, logging, datetime
from typing import Optional
import discord
from discord.ext import commands
from discord import app_commands
import config

log = logging.getLogger("extras")
SHARED: dict = {}


def _load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path, data):
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log.error("فشل حفظ %s: %s", path, e)


# ═══════════════════════════════════════════════════════════════
# ⏰ التذكيرات
# ═══════════════════════════════════════════════════════════════
REMINDERS = []


def parse_duration(text):
    if not text:
        return None
    pattern = re.compile(r"(\d+)\s*(d|h|m|s|يوم|ساعة|دقيقة|ثانية)", re.IGNORECASE)
    units = {"s": 1, "ثانية": 1, "m": 60, "دقيقة": 60,
             "h": 3600, "ساعة": 3600, "d": 86400, "يوم": 86400}
    total, found = 0, False
    for m in pattern.finditer(text):
        n = int(m.group(1))
        u = m.group(2).lower()
        if u in units:
            total += n * units[u]
            found = True
    return total if found and total > 0 else None


def format_duration(seconds):
    if seconds < 60:
        return f"{seconds} ثانية"
    if seconds < 3600:
        return f"{seconds // 60} دقيقة"
    if seconds < 86400:
        h = seconds // 3600
        m = (seconds % 3600) // 60
        return f"{h} ساعة" + (f" و {m} دقيقة" if m else "")
    d = seconds // 86400
    h = (seconds % 86400) // 3600
    return f"{d} يوم" + (f" و {h} ساعة" if h else "")


def load_reminders():
    global REMINDERS
    REMINDERS = _load_json(config.REMINDERS_FILE, [])


def save_reminders():
    _save_json(config.REMINDERS_FILE, REMINDERS)


async def reminder_loop(bot):
    await bot.wait_until_ready()
    while True:
        try:
            now = time.time()
            due = [r for r in REMINDERS if r["due"] <= now]
            for r in due:
                try:
                    user = await bot.fetch_user(r["user_id"])
                    if user:
                        embed = discord.Embed(
                            title="⏰ تذكير",
                            description=f"━━━━━━━━━━━━━━━━━━━━━━━━━\n**{r['text']}**\n━━━━━━━━━━━━━━━━━━━━━━━━━",
                            color=discord.Color.from_rgb(0, 122, 61),
                            timestamp=discord.utils.utcnow(),
                        )
                        if r.get("channel_id"):
                            ch = bot.get_channel(r["channel_id"])
                            if ch:
                                embed.add_field(name="📍 الروم", value=ch.mention, inline=False)
                        if r.get("original_link"):
                            embed.add_field(name="🔗 الرابط", value=r["original_link"], inline=False)
                        embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — التذكيرات")
                        await user.send(embed=embed)
                except Exception as e:
                    log.warning("فشل إرسال تذكير: %s", e)
                if r in REMINDERS:
                    REMINDERS.remove(r)
            if due:
                save_reminders()
        except Exception as e:
            log.exception("خطأ reminder_loop: %s", e)
        await asyncio.sleep(30)


# ═══════════════════════════════════════════════════════════════
# 🔒 التوقيف المؤقت
# ═══════════════════════════════════════════════════════════════
TEMP_ACTIONS = []


def load_temp_actions():
    global TEMP_ACTIONS
    TEMP_ACTIONS = _load_json(config.TEMP_ACTIONS_FILE, [])


def save_temp_actions():
    _save_json(config.TEMP_ACTIONS_FILE, TEMP_ACTIONS)


def add_temp_action(data):
    TEMP_ACTIONS.append(data)
    save_temp_actions()


async def temp_actions_loop(bot):
    await bot.wait_until_ready()
    while True:
        try:
            now = time.time()
            due = [a for a in TEMP_ACTIONS if a["until"] <= now]
            for action in due:
                try:
                    guild = bot.get_guild(action["guild_id"])
                    if guild:
                        member = guild.get_member(action["user_id"])
                        if action["type"] == "jail" and member:
                            remove_jail = SHARED.get("remove_jail")
                            if remove_jail:
                                await remove_jail(guild, member)
                        get_ch = SHARED.get("get_ch_admin_review")
                        ch = get_ch(guild) if get_ch else None
                        if ch:
                            embed = discord.Embed(
                                title="✅ انتهت مدة التوقيف المؤقت",
                                description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم الإفراج عن العضو تلقائياً**\n━━━━━━━━━━━━━━━━━━━━━━━━━",
                                color=discord.Color.green(),
                                timestamp=discord.utils.utcnow(),
                            )
                            embed.add_field(
                                name="🚔 العضو",
                                value=f"<@{action['user_id']}> (`{action['user_id']}`)",
                                inline=False,
                            )
                            if action.get("reason"):
                                embed.add_field(name="📋 السبب", value=action["reason"], inline=False)
                            embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام العدالة")
                            try:
                                await ch.send(embed=embed)
                            except Exception:
                                pass
                except Exception as e:
                    log.exception("فشل إنهاء عقوبة: %s", e)
                if action in TEMP_ACTIONS:
                    TEMP_ACTIONS.remove(action)
            if due:
                save_temp_actions()
        except Exception as e:
            log.exception("خطأ temp_actions_loop: %s", e)
        await asyncio.sleep(30)


# ═══════════════════════════════════════════════════════════════
# 🎣 Anti-Phishing + Auto-Mod
# ═══════════════════════════════════════════════════════════════
PHISHING_PATTERN = re.compile(
    r"(https?://)?([a-z0-9\-\.]+\.[a-z]{2,})(/[^\s]*)?", re.IGNORECASE
)
ZALGO_RE = re.compile(
    r"[\u0300-\u036f\u0489\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]"
)


def detect_phishing(content):
    if not content:
        return None
    lower = content.lower()
    for d in config.PHISHING_DOMAINS:
        if d in lower:
            return d
    for m in PHISHING_PATTERN.finditer(content):
        domain = m.group(2).lower()
        suspicious = ["discord", "dlscord", "discrod", "steam", "stearn",
                      "twitch", "nitro", "free-gift", "gift-claim"]
        if any(p in domain for p in suspicious):
            if not any(o in domain for o in [
                "discord.com", "discord.gg", "discordapp.com",
                "steampowered.com", "steamcommunity.com", "twitch.tv"
            ]):
                return domain
    if PHISHING_PATTERN.search(content):
        for kw in config.PHISHING_KEYWORDS:
            if kw.lower() in lower:
                return f"keyword: {kw} + رابط"
    return None


def symbol_percent(text):
    if not text:
        return 0.0
    return sum(1 for c in text if not c.isalnum() and not c.isspace()) / len(text)


def count_zalgo(text):
    return len(ZALGO_RE.findall(text))


def automod_check(message):
    if not config.AUTOMOD_ENABLED:
        return None
    s = config.AUTOMOD_SETTINGS
    content = message.content or ""
    if len(message.mentions) > s["max_mentions"]:
        return {"reason": "spam_mentions", "action": s["mentions_action"],
                "detail": f"{len(message.mentions)} منشن"}
    if count_zalgo(content) > s["max_zalgo"]:
        return {"reason": "zalgo", "action": s["zalgo_action"],
                "detail": f"{count_zalgo(content)} رمز مشوه"}
    if len(content) >= 10 and symbol_percent(content) > s["max_symbols_percent"]:
        return {"reason": "spam_symbols", "action": s["symbols_action"],
                "detail": f"{int(symbol_percent(content) * 100)}% رموز"}
    lower = content.lower()
    for w in config.BAD_WORDS:
        if w.lower() in lower:
            return {"reason": "bad_word",
                    "action": s.get("bad_words_action", "warn"), "detail": w}
    return None


async def process_message(bot, message):
    """⚠️ هذه الدالة تُستدعى من main.py — تعالج التصيد والرقابة التلقائية"""
    if message.author.bot or not message.guild:
        return False
    is_exempted = SHARED.get("is_exempted")
    if is_exempted and is_exempted(message.author):
        return False

    guild = message.guild
    member = message.author
    has_text = bool((message.content or "").strip())

    # Anti-Phishing
    if config.ANTI_PHISHING_ENABLED and has_text:
        phishing_url = detect_phishing(message.content or "")
        if phishing_url:
            try:
                await message.delete()
            except Exception:
                pass
            apply_jail = SHARED.get("apply_jail")
            punishment_msg = ""
            if apply_jail:
                ok, msg = await apply_jail(
                    guild, member, f"Anti-Phishing: {phishing_url}", "دائم", None
                )
                punishment_msg = msg
            get_ch = SHARED.get("get_ch_admin_review")
            log_ch = get_ch(guild) if get_ch else None
            if log_ch:
                embed = discord.Embed(
                    title="🎣 محاولة تصيّد",
                    description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم كشف رابط تصيد وحماية الأعضاء**\n━━━━━━━━━━━━━━━━━━━━━━━━━",
                    color=discord.Color.from_rgb(139, 0, 0),
                    timestamp=discord.utils.utcnow(),
                )
                embed.set_author(name=str(member), icon_url=member.display_avatar.url)
                embed.add_field(name="👤 المخالف",
                                value=f"{member.mention}\n`{member.id}`", inline=False)
                embed.add_field(name="🔗 الرابط", value=f"```{phishing_url}```", inline=False)
                embed.add_field(name="💬 الرسالة",
                                value=f"```{(message.content or '')[:500]}```", inline=False)
                embed.add_field(name="🔨 العقوبة",
                                value=punishment_msg or "توقيف دائم", inline=False)
                embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — تم الحماية")
                try:
                    await log_ch.send(embed=embed)
                except Exception:
                    pass
            return True

    # Auto-Mod
    if config.AUTOMOD_ENABLED and has_text:
        result = automod_check(message)
        if result:
            try:
                await message.delete()
            except Exception:
                pass
            reason, action, detail = result["reason"], result["action"], result["detail"]
            action_taken = "حذف الرسالة"
            if action == "warn":
                USER_WARNINGS = SHARED.get("USER_WARNINGS")
                save_warnings = SHARED.get("save_warnings")
                if USER_WARNINGS is not None:
                    USER_WARNINGS.setdefault(member.id, []).append({
                        "reason": f"Auto-Mod: {reason} ({detail})",
                        "warned_by": "Auto-Mod",
                        "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    })
                    if save_warnings:
                        await save_warnings()
                    warn_count = len(USER_WARNINGS[member.id])
                    action_taken = f"إنذار رقم {warn_count}"
                    if warn_count >= 3:
                        apply_jail = SHARED.get("apply_jail")
                        if apply_jail:
                            ok, msg = await apply_jail(
                                guild, member,
                                f"Auto-Mod: بلوغ {warn_count} إنذارات", "دائم", None
                            )
                            action_taken += f"\n{msg} (توقيف دائم)"
                try:
                    await member.send(
                        f"🛡️ **تنبيه تلقائي**\n━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"📍 {guild.name}\n⚖️ السبب: `{reason}`\n📊 {detail}\n"
                        f"🔨 {action_taken}\n\n🇸🇦〢Kingdom of Saudi Arabia"
                    )
                except Exception:
                    pass
            elif action == "timeout":
                try:
                    await member.timeout(
                        discord.utils.utcnow() + datetime.timedelta(minutes=10),
                        reason=f"Auto-Mod: {reason}",
                    )
                    action_taken = "تايم آوت 10 دقائق"
                except Exception as e:
                    action_taken = f"فشل: {e}"
            elif action == "delete_only":
                action_taken = "حذف الرسالة فقط"
            get_ch = SHARED.get("get_ch_admin_review")
            log_ch = get_ch(guild) if get_ch else None
            if log_ch:
                embed = discord.Embed(
                    title="🛡️ رقابة تلقائية",
                    description="━━━━━━━━━━━━━━━━━━━━━━━━━\n**تم كشف مخالفة**\n━━━━━━━━━━━━━━━━━━━━━━━━━",
                    color=discord.Color.orange(),
                    timestamp=discord.utils.utcnow(),
                )
                embed.set_author(name=str(member), icon_url=member.display_avatar.url)
                embed.add_field(name="👤 العضو",
                                value=f"{member.mention}\n`{member.id}`", inline=False)
                embed.add_field(name="📍 الروم", value=message.channel.mention, inline=True)
                embed.add_field(name="🔍 النوع", value=f"`{reason}`", inline=True)
                embed.add_field(name="📊 التفاصيل", value=detail, inline=True)
                embed.add_field(name="⚠️ الإجراء", value=action_taken, inline=False)
                embed.add_field(name="💬 الرسالة",
                                value=f"```{(message.content or '')[:500]}```", inline=False)
                embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام الرقابة")
                try:
                    await log_ch.send(embed=embed)
                except Exception:
                    pass
            return True

    return False


# ═══════════════════════════════════════════════════════════════
# 👋 Welcome Card
# ═══════════════════════════════════════════════════════════════
def _wrap_text(text, n=20):
    return text if len(text) <= n else text[:n - 1] + "..."


async def make_welcome_card(member):
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    try:
        w, h = config.WELCOME_CARD_SIZE
        img = Image.new("RGB", (w, h), config.WELCOME_CARD_BG_COLOR)
        draw = ImageDraw.Draw(img)
        cx, cy, r = 150, h // 2, 100
        draw.ellipse([cx - r - 5, cy - r - 5, cx + r + 5, cy + r + 5],
                     fill=config.WELCOME_CARD_ACCENT)
        avatar_bytes = await member.display_avatar.replace(size=256, format="png").read()
        avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize(
            (r * 2, r * 2), Image.LANCZOS
        )
        mask = Image.new("L", (r * 2, r * 2), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, r * 2, r * 2], fill=255)
        img.paste(avatar, (cx - r, cy - r), mask)
        font_big = font_small = None
        for path in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "arial.ttf"]:
            if os.path.exists(path):
                try:
                    font_big = ImageFont.truetype(path, 56)
                    font_small = ImageFont.truetype(path, 24)
                    break
                except Exception:
                    continue
        if not font_big:
            font_big = font_small = ImageFont.load_default()
        tx = 320
        draw.text((tx, h // 2 - 60), config.WELCOME_CARD_TITLE,
                  fill=config.WELCOME_CARD_ACCENT, font=font_small)
        draw.text((tx, h // 2 - 25), _wrap_text(member.name),
                  fill=(255, 255, 255), font=font_big)
        draw.text((tx, h // 2 + 45),
                  config.WELCOME_CARD_SUBTITLE.format(count=member.guild.member_count),
                  fill=(180, 180, 180), font=font_small)
        draw.rectangle([tx, h // 2 + 90, w - 60, h // 2 + 93],
                       fill=config.WELCOME_CARD_ACCENT)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return buf
    except Exception as e:
        log.exception("فشل إنشاء Welcome Card: %s", e)
        return None


# ═══════════════════════════════════════════════════════════════
# 📊 إحصائيات السيرفر
# ═══════════════════════════════════════════════════════════════
_last_stats = 0.0


async def update_guild_stats(guild):
    global _last_stats
    if not config.STATS_ENABLED:
        return
    now = time.time()
    if now - _last_stats < 60:
        return
    _last_stats = now
    ch = guild.get_channel(config.CH_STATS.get("id", 0))
    if not ch:
        for name in config.CH_STATS["names"]:
            ch = discord.utils.get(guild.text_channels, name=name)
            if ch:
                break
    if not ch:
        return
    total = guild.member_count
    bots = sum(1 for m in guild.members if m.bot)
    humans = total - bots
    new_name = f"Members: {total} | H: {humans} | B: {bots}"
    try:
        if ch.name != new_name:
            await ch.edit(name=new_name, reason="تحديث الإحصائيات")
    except Exception:
        pass


# ═══════════════════════════════════════════════════════════════
# 💾 النسخ الاحتياطي الدوري
# ═══════════════════════════════════════════════════════════════
async def periodic_backup_loop(bot):
    await bot.wait_until_ready()
    while True:
        try:
            await asyncio.sleep(config.PERIODIC_BACKUP_HOURS * 3600)
            cache_full = SHARED.get("cache_full_guild")
            backup_name = SHARED.get("backup_guild_name")
            backup_icon = SHARED.get("backup_guild_icon")
            backup_banner = SHARED.get("backup_guild_banner")
            for guild in bot.guilds:
                try:
                    if cache_full:
                        await cache_full(guild)
                    if backup_name:
                        backup_name(guild)
                    if backup_icon:
                        await backup_icon(guild)
                    if backup_banner:
                        await backup_banner(guild)
                except Exception:
                    pass
        except Exception as e:
            log.exception("خطأ periodic_backup: %s", e)


# ═══════════════════════════════════════════════════════════════
# ⚙️ الأوامر (من extras)
# ═══════════════════════════════════════════════════════════════
def setup_commands(bot):
    @bot.tree.command(name="تذكير", description="⏰ ضع تذكيراً بعد مدة")
    async def remind_cmd(interaction: discord.Interaction, duration: str, text: str):
        seconds = parse_duration(duration)
        if not seconds:
            return await interaction.response.send_message(
                "❌ صيغة المدة غير صحيحة.\nأمثلة: `10m` / `2h` / `1d` / `1h30m`",
                ephemeral=True,
            )
        if seconds > 30 * 86400:
            return await interaction.response.send_message(
                "❌ الحد الأقصى 30 يوم.", ephemeral=True
            )
        check_rl = SHARED.get("check_rate_limit")
        if check_rl:
            ok, wait = check_rl(interaction.user.id, "تذكير")
            if not ok:
                return await interaction.response.send_message(
                    f"⏱️ تجاوزت الحد. انتظر **{wait}** ثانية.", ephemeral=True
                )
        REMINDERS.append({
            "user_id": interaction.user.id,
            "channel_id": interaction.channel_id,
            "text": text,
            "due": time.time() + seconds,
            "original_link": getattr(interaction.channel, "jump_url", None),
        })
        save_reminders()
        await interaction.response.send_message(
            f"⏰ **تم وضع التذكير**\n━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"🕐 بعد: {format_duration(seconds)}\n📝 {text}\n\n"
            f"🇸🇦〢Kingdom of Saudi Arabia",
            ephemeral=True,
        )

    @bot.tree.command(name="توقيف_مؤقت", description="🚔 توقيف مؤقت مع فك تلقائي")
    async def tempjail_cmd(
        interaction: discord.Interaction,
        member: discord.Member,
        duration: str,
        reason: str = "لم يحدد",
    ):
        check_control = SHARED.get("require_control")
        if check_control and not await check_control(interaction):
            return
        seconds = parse_duration(duration)
        if not seconds:
            return await interaction.response.send_message(
                "❌ صيغة غير صحيحة.\nأمثلة: `1h` / `1d` / `7d`", ephemeral=True
            )
        if seconds > 30 * 86400:
            return await interaction.response.send_message(
                "❌ الحد 30 يوم.", ephemeral=True
            )
        apply_jail = SHARED.get("apply_jail")
        if not apply_jail:
            return await interaction.response.send_message(
                "❌ خطأ داخلي.", ephemeral=True
            )
        ok, msg = await apply_jail(
            interaction.guild, member,
            f"توقيف مؤقت ({format_duration(seconds)}) بواسطة {interaction.user}: {reason}",
            format_duration(seconds), interaction.user,
        )
        if not ok:
            return await interaction.response.send_message(msg, ephemeral=True)
        add_temp_action({
            "guild_id": interaction.guild.id,
            "user_id": member.id,
            "type": "jail",
            "until": time.time() + seconds,
            "moderator": interaction.user.id,
            "reason": reason,
        })
        try:
            await member.send(
                f"🚔 **قرار توقيف مؤقت**\n━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                f"📍 **السيرفر:** {interaction.guild.name}\n"
                f"⏱️ **المدة:** `{format_duration(seconds)}`\n"
                f"📋 **السبب:** ```{reason}```\n\n"
                f"⏳ سيُفك تلقائياً بعد انتهاء المدة.\n\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━\n🇸🇦〢Kingdom of Saudi Arabia"
            )
        except Exception:
            pass
        await interaction.response.send_message(
            f"{msg}\n⏱️ المدة: {format_duration(seconds)}", ephemeral=True
        )

    @bot.tree.command(name="قائمة_التوقيف_المؤقت",
                      description="📋 عرض التوقيفات المؤقتة النشطة")
    async def temp_list_cmd(interaction: discord.Interaction):
        check_control = SHARED.get("require_control")
        if check_control and not await check_control(interaction):
            return
        guild_actions = [a for a in TEMP_ACTIONS if a["guild_id"] == interaction.guild.id]
        if not guild_actions:
            return await interaction.response.send_message(
                "ℹ️ لا توجد توقيفات مؤقتة نشطة.", ephemeral=True
            )
        lines = []
        now = time.time()
        for a in guild_actions[:20]:
            remaining = int(a["until"] - now)
            lines.append(f"🚔 <@{a['user_id']}> — تبقى: **{format_duration(remaining)}**")
        embed = discord.Embed(
            title="🚔 التوقيفات المؤقتة النشطة",
            description="━━━━━━━━━━━━━━━━━━━━━━━━━\n" + "\n".join(lines) + "\n━━━━━━━━━━━━━━━━━━━━━━━━━",
            color=discord.Color.orange(),
            timestamp=discord.utils.utcnow(),
        )
        embed.set_footer(text="🇸🇦〢Kingdom of Saudi Arabia — نظام العدالة")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @bot.tree.command(name="نسخة_احتياطية",
                      description="💾 أخذ نسخة احتياطية فورية")
    async def backup_now_cmd(interaction: discord.Interaction):
        check_control = SHARED.get("require_control")
        if check_control and not await check_control(interaction):
            return
        await interaction.response.defer(ephemeral=True)
        try:
            if SHARED.get("cache_full_guild"):
                await SHARED["cache_full_guild"](interaction.guild)
            if SHARED.get("backup_guild_name"):
                SHARED["backup_guild_name"](interaction.guild)
            if SHARED.get("backup_guild_icon"):
                await SHARED["backup_guild_icon"](interaction.guild)
            if SHARED.get("backup_guild_banner"):
                await SHARED["backup_guild_banner"](interaction.guild)
            await interaction.followup.send(
                "💾 **نسخة احتياطية كاملة**\n━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                "✅ الرومات والرتب\n✅ الاسم\n✅ الأيقونة\n✅ البانر\n\n"
                "🇸🇦〢Kingdom of Saudi Arabia — نظام الحماية",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"❌ فشل: `{str(e)[:200]}`", ephemeral=True)


# ═══════════════════════════════════════════════════════════════
# 🚀 load_extras — نقطة التحميل
# ═══════════════════════════════════════════════════════════════
def load_extras(bot, shared):
    SHARED.clear()
    SHARED.update(shared)
    load_reminders()
    load_temp_actions()
    setup_commands(bot)

    async def welcome_card_handler(member):
        if not config.WELCOME_CARD_ENABLED:
            return
        get_ch = SHARED.get("get_ch_welcome")
        ch = get_ch(member.guild) if get_ch else None
        if not ch:
            return
        card = await make_welcome_card(member)
        if card:
            try:
                await ch.send(
                    content=f"Welcome {member.mention}",
                    file=discord.File(card, filename="welcome.png"),
                )
                return
            except Exception as e:
                log.warning("فشل إرسال Welcome Card: %s", e)
        embed = discord.Embed(
            title="🇸🇦 عضو جديد!",
            description=f"مرحباً {member.mention} في 🇸🇦〢Kingdom of Saudi Arabia",
            color=discord.Color.from_rgb(0, 122, 61),
        )
        embed.set_thumbnail(url=member.display_avatar.url)
        try:
            await ch.send(content=member.mention, embed=embed)
        except Exception:
            pass

    bot.add_listener(welcome_card_handler, "on_member_join")

    async def start_tasks():
        if getattr(bot, "_extras_started", False):
            return
        bot._extras_started = True
        asyncio.create_task(reminder_loop(bot))
        asyncio.create_task(temp_actions_loop(bot))
        if config.PERIODIC_BACKUP_ENABLED:
            asyncio.create_task(periodic_backup_loop(bot))

        async def stats_loop():
            while True:
                try:
                    for g in bot.guilds:
                        await update_guild_stats(g)
                except Exception as e:
                    log.warning("خطأ stats: %s", e)
                await asyncio.sleep(config.STATS_UPDATE_MINUTES * 60)

        asyncio.create_task(stats_loop())

    bot.add_listener(start_tasks, "on_ready")
    log.info("تم تحميل extras.py")