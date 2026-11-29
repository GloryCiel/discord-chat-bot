"""Discord application bootstrap and command synchronization."""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands

from src.cogs.ai_chat import AiChatCog
from src.cogs.general import GeneralCog
from src.cogs.music import MusicCog
from src.config.settings import AiSettings, Settings
from src.domain.chat import ChatCompletionClient
from src.integrations.claude_client import ClaudeChatClient
from src.integrations.groq_client import GroqChatClient
from src.integrations.media_extractor import YtDlpMediaExtractor
from src.services.chat_fallback import FallbackChatClient
from src.services.chat_rate_limit import UserRateLimiter
from src.services.chat_sessions import ChatSessionManager
from src.services.music import MusicService

logger = logging.getLogger(__name__)


def build_chat_client(settings: AiSettings) -> ChatCompletionClient | None:
    """Return Claude backed by Groq, whichever one has a key, or None."""
    claude = (
        ClaudeChatClient(settings.anthropic_api_key, settings.claude_model)
        if settings.anthropic_api_key
        else None
    )
    groq = (
        GroqChatClient(settings.groq_api_key, settings.groq_model)
        if settings.groq_api_key
        else None
    )
    if claude and groq:
        logger.info(
            "AI chat uses Claude (%s) with Groq (%s) as its backup",
            settings.claude_model,
            settings.groq_model,
        )
        return FallbackChatClient(claude, groq, fallback_name="Groq")
    if claude:
        logger.info("AI chat uses Claude (%s)", settings.claude_model)
    elif groq:
        logger.info("AI chat uses Groq (%s)", settings.groq_model)
    else:
        logger.info("AI chat is off: no ANTHROPIC_API_KEY or GROQ_API_KEY")
    return claude or groq


class DiscordBot(commands.Bot):
    def __init__(self, settings: Settings, intents: discord.Intents | None = None):
        if intents is None:
            intents = discord.Intents.default()
            intents.message_content = True
            intents.members = True

        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
        )
        self.settings = settings
        self.logger = logging.getLogger(__name__)
        self._synced_guild_ids: set[int] = set()

        timezone = ZoneInfo(settings.ai.timezone)
        self.chat_sessions = ChatSessionManager(
            build_chat_client(settings.ai),
            settings.ai.system_prompt,
            clock=lambda: datetime.now(timezone),
        )
        self.chat_rate_limiter = UserRateLimiter(settings.ai.user_messages_per_minute)
        self.music_service = MusicService(YtDlpMediaExtractor())

    async def setup_hook(self) -> None:
        await self.add_cog(AiChatCog(self.chat_sessions, self.chat_rate_limiter))
        await self.add_cog(GeneralCog(self))
        await self.add_cog(MusicCog(self.music_service))

        synced = await self.tree.sync()
        self.logger.info("Synced %s global Discord commands", len(synced))

    async def on_ready(self) -> None:
        if self.user is None:
            return
        self.logger.info("Logged in as %s (ID: %s)", self.user, self.user.id)

        for guild in self.guilds:
            await self._sync_guild_commands(guild)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        await self._sync_guild_commands(guild)

    async def _sync_guild_commands(self, guild: discord.Guild) -> None:
        if guild.id in self._synced_guild_ids:
            return
        try:
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            self._synced_guild_ids.add(guild.id)
            self.logger.info(
                "Synced %s commands to %s (ID: %s)",
                len(synced),
                guild.name,
                guild.id,
            )
        except Exception:
            self.logger.exception("Discord command sync failed for guild %s", guild.id)

    async def close(self) -> None:
        await self.music_service.shutdown()
        await super().close()
