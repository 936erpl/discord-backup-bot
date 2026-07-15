# discord-backup-bot

Discord bot that snapshots a server's structure (roles, categories, channels,
permission overwrites, emojis, core settings) and can wipe and restore a
server from any saved snapshot.

## Commands

- `/backup create [name]` — capture the current server into a snapshot,
  stored as JSON under `data/<guild_id>/<snapshot_id>.json`. Requires
  Manage Server.
- `/backup list` — list saved snapshots for the server.
- `/backup info <snapshot_id>` — show details of one snapshot.
- `/backup restore <snapshot_id> [restore_emojis]` — delete every current
  channel and role, then recreate them from the snapshot. Destructive,
  gated behind a confirm/cancel button and requires Administrator.
- `/backup delete <snapshot_id>` — remove a stored snapshot. Requires
  Manage Server.

## Setup

```
pip install -r requirements.txt
cp .env.example .env
```

Fill `DISCORD_TOKEN` in `.env` with a bot token from the Discord Developer
Portal. No privileged intents are required. Invite the bot with the
`applications.commands`, `bot` scopes and Administrator permission (it needs
to create/delete roles and channels, and its top role must sit above any
role it will manage).

```
python bot.py
```

## How restore works

1. Roles are recreated first (name, colour, hoist, mentionable,
   permission bitfield), then repositioned to match the snapshot order.
   An id map translates old role ids to the newly created roles.
2. Categories are recreated, then channels, each placed under its mapped
   category with permission overwrites translated through the role id
   map (member-targeted overwrites use the member id directly, since
   members are not touched by a restore).
3. Emojis are optionally re-downloaded from their CDN URL and re-uploaded.
4. Server-level settings (verification level, AFK timeout) are reapplied.

Roles at or above the bot's own top role, and any managed
(integration/bot) roles, are left untouched during wipe since the bot
cannot act on them. Every step that can fail (rate limits, missing
permissions, deleted CDN assets) is caught individually and reported as a
warning list at the end instead of aborting the whole restore.

## Limitations

- Channel/role permission overwrites for roles outside the snapshot
  (created after backup) are not preserved on restore, since restore wipes
  all current roles/channels first.
- Category/channel positions are approximated via creation order and the
  `position` field, not guaranteed pixel-identical to Discord's own
  reordering quirks.
- Message history, threads, and webhooks are not backed up.
