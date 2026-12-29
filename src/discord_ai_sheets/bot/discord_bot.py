from __future__ import annotations

import logging
from pathlib import Path

import discord
from discord import app_commands

from discord_ai_sheets.agent.orchestrator import SheetsAgentOrchestrator
from discord_ai_sheets.agent.providers import build_provider
from discord_ai_sheets.agent.tools import ToolExecutor
from discord_ai_sheets.audit import AuditLogger
from discord_ai_sheets.bot.permissions import RBACPolicy
from discord_ai_sheets.config import Settings
from discord_ai_sheets.models import AccessRole, UserContext
from discord_ai_sheets.storage import ExcelSheetStore, GoogleSheetsStore, SheetStore

logger = logging.getLogger("discord_ai_sheets")


def build_runtime(settings: Settings) -> tuple[SheetsAgentOrchestrator, SheetStore, RBACPolicy, AuditLogger]:
    """Monta todas as dependencias da aplicacao (Storage, RBAC, Audit, LLM e Orquestrador)."""
    if settings.storage_backend == "google_sheets":
        store: SheetStore = GoogleSheetsStore(
            spreadsheet_id=settings.google_sheets_spreadsheet_id,
            service_account_file=settings.google_service_account_file,
        )
    else:
        store = ExcelSheetStore(workbook_path=settings.excel_workbook_path, auto_seed=True)

    rbac = RBACPolicy(
        admin_roles=settings.admin_role_set,
        analyst_roles=settings.analyst_role_set,
    )
    audit = AuditLogger(log_path=settings.audit_log_path, store=store)
    executor = ToolExecutor(store=store, rbac=rbac, audit=audit, export_dir=settings.export_dir)
    provider = build_provider(settings)
    orchestrator = SheetsAgentOrchestrator(provider=provider, tool_executor=executor)
    return orchestrator, store, rbac, audit


def _build_user_context(member: discord.abc.User, channel_name: str, rbac: RBACPolicy) -> UserContext:
    role_names: list[str] = []
    is_admin = False
    if isinstance(member, discord.Member):
        role_names = [r.name for r in member.roles]
        is_admin = bool(member.guild_permissions.administrator)
    access_role = rbac.resolve_role(role_names, is_guild_admin=is_admin)
    return UserContext(
        user_id=str(member.id),
        username=member.display_name,
        discord_roles=role_names,
        access_role=access_role,
        channel=channel_name,
    )


class SheetsAgentBot(discord.Client):
    """Bot Discord corporativo com slash commands (/perguntar, /planilhas, /relatorio, /auditoria)."""

    def __init__(self, settings: Settings) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.settings = settings
        self.tree = app_commands.CommandTree(self)
        self.orchestrator, self.store, self.rbac, self.audit = build_runtime(settings)
        self._register_commands()

    async def setup_hook(self) -> None:
        if self.settings.discord_guild_id:
            guild = discord.Object(id=int(self.settings.discord_guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Slash commands sincronizados na guild %s.", self.settings.discord_guild_id)
        else:
            await self.tree.sync()
            logger.info("Slash commands sincronizados globalmente.")

    async def on_ready(self) -> None:
        logger.info("Bot conectado como %s (provedor LLM: %s)", self.user, self.settings.llm_provider)

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or self.user is None:
            return
        if self.user not in message.mentions:
            return

        cleaned_prompt = message.content.replace(f"<@{self.user.id}>", "").replace(f"<@!{self.user.id}>", "").strip()
        if not cleaned_prompt:
            await message.reply("Mencione o bot com sua pergunta sobre as planilhas ou use `/perguntar`.")
            return

        channel_name = getattr(message.channel, "name", "dm")
        user_ctx = _build_user_context(message.author, channel_name, self.rbac)
        async with message.channel.typing():
            response = await self.orchestrator.handle_prompt(cleaned_prompt, user_ctx)

        embed = self._format_embed(cleaned_prompt, response.answer, user_ctx, len(response.tool_calls_executed))
        files = [discord.File(Path(f)) for f in response.exported_files if Path(f).exists()]
        await message.reply(embed=embed, files=files)

    def _register_commands(self) -> None:
        @self.tree.command(name="perguntar", description="Consulta ou opera planilhas usando linguagem natural")
        @app_commands.describe(pergunta="Ex.: total de vendas por regiao ou vendas pendentes")
        async def perguntar(interaction: discord.Interaction, pergunta: str) -> None:
            await interaction.response.defer(thinking=True)
            channel_name = getattr(interaction.channel, "name", "slash")
            user_ctx = _build_user_context(interaction.user, channel_name, self.rbac)
            response = await self.orchestrator.handle_prompt(pergunta, user_ctx)
            embed = self._format_embed(pergunta, response.answer, user_ctx, len(response.tool_calls_executed))
            files = [discord.File(Path(f)) for f in response.exported_files if Path(f).exists()]
            await interaction.followup.send(embed=embed, files=files)

        @self.tree.command(name="planilhas", description="Lista abas, colunas e quantidade de registros disponiveis")
        async def planilhas(interaction: discord.Interaction) -> None:
            await interaction.response.defer(thinking=True)
            channel_name = getattr(interaction.channel, "name", "slash")
            user_ctx = _build_user_context(interaction.user, channel_name, self.rbac)
            response = await self.orchestrator.handle_prompt("listar todas as abas", user_ctx)
            embed = self._format_embed("Estrutura da Planilha", response.answer, user_ctx, 1)
            await interaction.followup.send(embed=embed)

        @self.tree.command(name="relatorio", description="Exporta uma aba da planilha em CSV (requer Analyst/Admin)")
        @app_commands.describe(aba="Nome da aba (Vendas, Despesas ou Estoque)")
        async def relatorio(interaction: discord.Interaction, aba: str = "Vendas") -> None:
            await interaction.response.defer(thinking=True)
            channel_name = getattr(interaction.channel, "name", "slash")
            user_ctx = _build_user_context(interaction.user, channel_name, self.rbac)
            response = await self.orchestrator.handle_prompt(f"exportar relatorio csv de {aba}", user_ctx)
            embed = self._format_embed(f"Relatorio: {aba}", response.answer, user_ctx, len(response.tool_calls_executed))
            files = [discord.File(Path(f)) for f in response.exported_files if Path(f).exists()]
            await interaction.followup.send(embed=embed, files=files)

        @self.tree.command(name="auditoria", description="Exibe as ultimas acoes auditadas (restrito a Admin)")
        async def auditoria(interaction: discord.Interaction) -> None:
            channel_name = getattr(interaction.channel, "name", "slash")
            user_ctx = _build_user_context(interaction.user, channel_name, self.rbac)
            if user_ctx.access_role != AccessRole.ADMIN:
                await interaction.response.send_message(
                    "Permissao negada: `/auditoria` e restrito a usuarios com papel `admin`.",
                    ephemeral=True,
                )
                return
            entries = self.audit.recent_entries(limit=8)
            if not entries:
                await interaction.response.send_message("Nenhum registro de auditoria ainda.", ephemeral=True)
                return
            lines = [
                f"- `{e.timestamp.strftime('%Y-%m-%d %H:%M')}` | **{e.username}** (`{e.access_role.value}`) "
                f"-> `{e.tool_name}` [{e.status}]"
                for e in entries
            ]
            embed = discord.Embed(
                title="Ultimos Eventos de Auditoria",
                description="\n".join(lines),
                color=discord.Color.blurple(),
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)

    @staticmethod
    def _format_embed(title: str, answer: str, user: UserContext, tools_count: int) -> discord.Embed:
        embed = discord.Embed(
            title=title[:250],
            description=answer[:4000],
            color=discord.Color.teal(),
        )
        embed.set_footer(text=f"Papel RBAC: {user.access_role.value} | Ferramentas executadas: {tools_count}")
        return embed


def main() -> None:
    settings = Settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    if not settings.discord_bot_token:
        raise SystemExit(
            "DISCORD_BOT_TOKEN nao configurado no .env. "
            "Para testar localmente sem Discord, execute: python -m discord_ai_sheets.cli_demo"
        )
    bot = SheetsAgentBot(settings)
    bot.run(settings.discord_bot_token)


if __name__ == "__main__":
    main()
