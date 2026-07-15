import asyncio
from datetime import datetime, timezone

import aiohttp
import discord

CREATE_DELAY = 0.35


def _overwrite_to_dict(target, overwrite: discord.PermissionOverwrite) -> dict:
    allow, deny = overwrite.pair()
    kind = "role" if isinstance(target, discord.Role) else "member"
    return {
        "type": kind,
        "id": str(target.id),
        "name": target.name if kind == "role" else None,
        "allow": allow.value,
        "deny": deny.value,
    }


def _channel_to_dict(channel) -> dict:
    data = {
        "id": str(channel.id),
        "type": str(channel.type),
        "name": channel.name,
        "position": channel.position,
        "category_id": str(channel.category_id) if channel.category_id else None,
        "overwrites": [_overwrite_to_dict(t, o) for t, o in channel.overwrites.items()],
    }
    if isinstance(channel, discord.TextChannel):
        data["topic"] = channel.topic
        data["nsfw"] = channel.nsfw
        data["slowmode_delay"] = channel.slowmode_delay
    elif isinstance(channel, discord.VoiceChannel):
        data["bitrate"] = channel.bitrate
        data["user_limit"] = channel.user_limit
    return data


def capture_guild(guild: discord.Guild, name: str | None) -> dict:
    roles = [
        {
            "id": str(role.id),
            "name": role.name,
            "colour": role.colour.value,
            "hoist": role.hoist,
            "mentionable": role.mentionable,
            "permissions": role.permissions.value,
            "position": role.position,
        }
        for role in guild.roles
        if not role.is_default() and not role.managed
    ]
    categories = [_channel_to_dict(c) for c in sorted(guild.categories, key=lambda c: c.position)]
    channels = [
        _channel_to_dict(c)
        for c in sorted(guild.channels, key=lambda c: c.position)
        if not isinstance(c, discord.CategoryChannel)
    ]
    emojis = [
        {"name": e.name, "url": str(e.url), "animated": e.animated}
        for e in guild.emojis
    ]
    return {
        "guild_id": str(guild.id),
        "guild_name": guild.name,
        "name": name,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "settings": {
            "verification_level": str(guild.verification_level),
            "afk_timeout": guild.afk_timeout,
            "afk_channel_name": guild.afk_channel.name if guild.afk_channel else None,
        },
        "roles": sorted(roles, key=lambda r: r["position"]),
        "categories": categories,
        "channels": channels,
        "emojis": emojis,
    }


async def wipe_guild(guild: discord.Guild, log: list[str], keep_channel_id: int | None = None) -> None:
    bot_top_position = guild.me.top_role.position
    for channel in list(guild.channels):
        if channel.id == keep_channel_id:
            continue
        try:
            await channel.delete(reason="backup restore: wipe")
            await asyncio.sleep(CREATE_DELAY)
        except discord.HTTPException as exc:
            log.append(f"canal {channel.name}: suppression echouee ({exc})")
    for role in list(guild.roles):
        if role.is_default() or role.managed:
            continue
        if role.position >= bot_top_position:
            log.append(f"role {role.name}: ignore (au-dessus du role du bot)")
            continue
        try:
            await role.delete(reason="backup restore: wipe")
            await asyncio.sleep(CREATE_DELAY)
        except discord.HTTPException as exc:
            log.append(f"role {role.name}: suppression echouee ({exc})")


def _permissions_from(data: dict) -> discord.Permissions:
    return discord.Permissions(data["permissions"])


async def _restore_roles(guild: discord.Guild, data: dict, log: list[str]) -> dict[str, discord.Role]:
    id_map: dict[str, discord.Role] = {}
    for entry in sorted(data["roles"], key=lambda r: r["position"]):
        try:
            role = await guild.create_role(
                name=entry["name"],
                colour=discord.Colour(entry["colour"]),
                hoist=entry["hoist"],
                mentionable=entry["mentionable"],
                permissions=_permissions_from(entry),
                reason="backup restore",
            )
            id_map[entry["id"]] = role
            await asyncio.sleep(CREATE_DELAY)
        except discord.HTTPException as exc:
            log.append(f"role {entry['name']}: creation echouee ({exc})")
    try:
        ordered = sorted(id_map.items(), key=lambda kv: next(r["position"] for r in data["roles"] if r["id"] == kv[0]))
        positions = {role: idx + 1 for idx, (_, role) in enumerate(ordered)}
        if positions:
            await guild.edit_role_positions(positions=positions)
    except discord.HTTPException as exc:
        log.append(f"repositionnement des roles echoue ({exc})")
    return id_map


def _build_overwrites(entry: dict, id_map: dict[str, discord.Role], guild: discord.Guild) -> dict:
    overwrites = {}
    for ow in entry.get("overwrites", []):
        allow = discord.Permissions(ow["allow"])
        deny = discord.Permissions(ow["deny"])
        perm = discord.PermissionOverwrite.from_pair(allow, deny)
        if ow["type"] == "role":
            role = id_map.get(ow["id"])
            if role is None and ow.get("name"):
                role = discord.utils.get(guild.roles, name=ow["name"])
            if role:
                overwrites[role] = perm
        else:
            member = guild.get_member(int(ow["id"]))
            if member:
                overwrites[member] = perm
    return overwrites


async def _restore_channels(
    guild: discord.Guild, data: dict, id_map: dict[str, discord.Role], log: list[str]
) -> None:
    category_map: dict[str, discord.CategoryChannel] = {}
    for entry in sorted(data["categories"], key=lambda c: c["position"]):
        try:
            overwrites = _build_overwrites(entry, id_map, guild)
            category = await guild.create_category(
                name=entry["name"], overwrites=overwrites, reason="backup restore"
            )
            category_map[entry["id"]] = category
            await asyncio.sleep(CREATE_DELAY)
        except discord.HTTPException as exc:
            log.append(f"categorie {entry['name']}: creation echouee ({exc})")

    for entry in sorted(data["channels"], key=lambda c: c["position"]):
        category = category_map.get(entry["category_id"]) if entry["category_id"] else None
        overwrites = _build_overwrites(entry, id_map, guild)
        try:
            if entry["type"] == str(discord.ChannelType.voice):
                await guild.create_voice_channel(
                    name=entry["name"],
                    category=category,
                    overwrites=overwrites,
                    bitrate=entry.get("bitrate") or 64000,
                    user_limit=entry.get("user_limit") or 0,
                    reason="backup restore",
                )
            else:
                await guild.create_text_channel(
                    name=entry["name"],
                    category=category,
                    overwrites=overwrites,
                    topic=entry.get("topic"),
                    nsfw=entry.get("nsfw", False),
                    slowmode_delay=entry.get("slowmode_delay", 0),
                    reason="backup restore",
                )
            await asyncio.sleep(CREATE_DELAY)
        except discord.HTTPException as exc:
            log.append(f"canal {entry['name']}: creation echouee ({exc})")


async def _restore_emojis(guild: discord.Guild, data: dict, log: list[str]) -> None:
    async with aiohttp.ClientSession() as session:
        for entry in data.get("emojis", []):
            try:
                async with session.get(entry["url"]) as resp:
                    if resp.status != 200:
                        log.append(f"emoji {entry['name']}: telechargement echoue")
                        continue
                    image = await resp.read()
                await guild.create_custom_emoji(name=entry["name"], image=image, reason="backup restore")
                await asyncio.sleep(CREATE_DELAY)
            except discord.HTTPException as exc:
                log.append(f"emoji {entry['name']}: creation echouee ({exc})")


async def apply_snapshot(guild: discord.Guild, data: dict, restore_emojis: bool) -> list[str]:
    log: list[str] = []
    id_map = await _restore_roles(guild, data, log)
    await _restore_channels(guild, data, id_map, log)
    if restore_emojis:
        await _restore_emojis(guild, data, log)
    settings = data.get("settings", {})
    try:
        level = settings.get("verification_level")
        if level:
            await guild.edit(verification_level=discord.VerificationLevel[level.split(".")[-1]])
    except (discord.HTTPException, KeyError) as exc:
        log.append(f"parametres du serveur: application echouee ({exc})")
    return log
