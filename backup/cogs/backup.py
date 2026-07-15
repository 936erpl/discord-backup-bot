from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands

from .. import snapshot, storage


def new_snapshot_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


class ConfirmView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=30)
        self.author_id = author_id
        self.value: bool | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Seul l'auteur de la commande peut confirmer.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirmer", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.value = True
        self.stop()
        await interaction.response.defer()

    @discord.ui.button(label="Annuler", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.value = False
        self.stop()
        await interaction.response.defer()


class BackupCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    group = app_commands.Group(name="backup", description="Sauvegarde et restauration du serveur")

    @group.command(name="create", description="Cree une sauvegarde du serveur")
    @app_commands.describe(name="Nom facultatif pour la sauvegarde")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def create(self, interaction: discord.Interaction, name: str | None = None):
        await interaction.response.defer(thinking=True)
        data = snapshot.capture_guild(interaction.guild, name)
        snapshot_id = new_snapshot_id()
        storage.save_snapshot(interaction.guild.id, snapshot_id, data)
        embed = discord.Embed(title="Sauvegarde creee", colour=discord.Colour.green())
        embed.add_field(name="ID", value=snapshot_id, inline=False)
        embed.add_field(name="Roles", value=str(len(data["roles"])))
        embed.add_field(name="Categories", value=str(len(data["categories"])))
        embed.add_field(name="Canaux", value=str(len(data["channels"])))
        embed.add_field(name="Emojis", value=str(len(data["emojis"])))
        await interaction.followup.send(embed=embed)

    @group.command(name="list", description="Liste les sauvegardes disponibles")
    async def list_snapshots(self, interaction: discord.Interaction):
        entries = storage.list_snapshots(interaction.guild.id)
        if not entries:
            await interaction.response.send_message("Aucune sauvegarde pour ce serveur.", ephemeral=True)
            return
        embed = discord.Embed(title="Sauvegardes disponibles", colour=discord.Colour.blurple())
        for entry in entries[:20]:
            label = entry["name"] if entry["name"] != entry["id"] else "sans nom"
            embed.add_field(
                name=f"{entry['id']} ({label})",
                value=(
                    f"roles: {entry['roles']} | categories: {entry['categories']} | "
                    f"canaux: {entry['channels']} | emojis: {entry['emojis']}"
                ),
                inline=False,
            )
        await interaction.response.send_message(embed=embed)

    @group.command(name="info", description="Details d'une sauvegarde")
    @app_commands.describe(snapshot_id="Identifiant de la sauvegarde")
    async def info(self, interaction: discord.Interaction, snapshot_id: str):
        data = storage.load_snapshot(interaction.guild.id, snapshot_id)
        if data is None:
            await interaction.response.send_message("Sauvegarde introuvable.", ephemeral=True)
            return
        embed = discord.Embed(title=f"Sauvegarde {snapshot_id}", colour=discord.Colour.blurple())
        embed.add_field(name="Serveur", value=data["guild_name"], inline=False)
        embed.add_field(name="Date", value=data["captured_at"], inline=False)
        embed.add_field(name="Roles", value=str(len(data["roles"])))
        embed.add_field(name="Categories", value=str(len(data["categories"])))
        embed.add_field(name="Canaux", value=str(len(data["channels"])))
        embed.add_field(name="Emojis", value=str(len(data["emojis"])))
        await interaction.response.send_message(embed=embed)

    @group.command(name="delete", description="Supprime une sauvegarde")
    @app_commands.describe(snapshot_id="Identifiant de la sauvegarde")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def delete(self, interaction: discord.Interaction, snapshot_id: str):
        ok = storage.delete_snapshot(interaction.guild.id, snapshot_id)
        if ok:
            await interaction.response.send_message(f"Sauvegarde {snapshot_id} supprimee.")
        else:
            await interaction.response.send_message("Sauvegarde introuvable.", ephemeral=True)

    @group.command(name="restore", description="Restaure le serveur a partir d'une sauvegarde (destructif)")
    @app_commands.describe(
        snapshot_id="Identifiant de la sauvegarde",
        restore_emojis="Recreer aussi les emojis (plus lent)",
    )
    @app_commands.checks.has_permissions(administrator=True)
    async def restore(self, interaction: discord.Interaction, snapshot_id: str, restore_emojis: bool = False):
        data = storage.load_snapshot(interaction.guild.id, snapshot_id)
        if data is None:
            await interaction.response.send_message("Sauvegarde introuvable.", ephemeral=True)
            return

        view = ConfirmView(interaction.user.id)
        warning = (
            f"**Attention**: ceci va supprimer tous les canaux et roles actuels du serveur "
            f"puis les recreer depuis la sauvegarde `{snapshot_id}` ({data['captured_at']}).\n"
            f"Cette action est irreversible. Confirmer ?"
        )
        await interaction.response.send_message(warning, view=view)
        await view.wait()

        if not view.value:
            await interaction.edit_original_response(content="Restauration annulee.", view=None)
            return

        await interaction.edit_original_response(content="Restauration en cours...", view=None)
        guild = interaction.guild
        origin_channel_id = interaction.channel_id
        log: list[str] = []
        await snapshot.wipe_guild(guild, log, keep_channel_id=origin_channel_id)
        log.extend(await snapshot.apply_snapshot(guild, data, restore_emojis))

        summary = f"Restauration terminee depuis `{snapshot_id}`."
        summary += (
            "\n\nLe canal ou la commande a ete lancee n'a pas ete supprime "
            "(il n'appartient pas a la sauvegarde) ; supprimez-le manuellement si besoin."
        )
        if log:
            details = "\n".join(f"- {line}" for line in log[:15])
            summary += f"\n\nAvertissements ({len(log)}):\n{details}"
        if len(summary) > 1900:
            summary = summary[:1900] + "\n..."
        await interaction.followup.send(summary)

    @create.error
    @delete.error
    @restore.error
    async def on_permission_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions):
            await interaction.response.send_message(
                "Permissions insuffisantes pour cette commande.", ephemeral=True
            )
        else:
            raise error


async def setup(bot: commands.Bot):
    await bot.add_cog(BackupCog(bot))
