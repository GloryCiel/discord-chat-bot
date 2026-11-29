import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from src.bot.bot import DiscordBot, build_chat_client
from src.config.settings import AiSettings, DiscordSettings
from src.integrations.claude_client import ClaudeChatClient
from src.integrations.groq_client import GroqChatClient
from src.services.chat_fallback import FallbackChatClient


def make_ai_settings(
    anthropic_api_key: str | None = None, groq_api_key: str | None = None
) -> AiSettings:
    return AiSettings(
        anthropic_api_key=anthropic_api_key,
        claude_model="claude-test",
        groq_api_key=groq_api_key,
        groq_model="groq-test",
        system_prompt="test-prompt",
        timezone="Asia/Seoul",
        user_messages_per_minute=10,
    )


class BuildChatClientTests(unittest.TestCase):
    def test_no_api_key_disables_ai_chat(self) -> None:
        self.assertIsNone(build_chat_client(make_ai_settings()))

    def test_both_keys_select_claude_backed_by_groq(self) -> None:
        client = build_chat_client(make_ai_settings("claude-key", "groq-key"))

        self.assertIsInstance(client, FallbackChatClient)

    def test_one_key_selects_that_provider_alone(self) -> None:
        claude = build_chat_client(make_ai_settings(anthropic_api_key="claude-key"))
        groq = build_chat_client(make_ai_settings(groq_api_key="groq-key"))

        self.assertIsInstance(claude, ClaudeChatClient)
        self.assertIsInstance(groq, GroqChatClient)


class BotCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_registers_expected_commands(self) -> None:
        settings = SimpleNamespace(
            ai=make_ai_settings(),
            discord=DiscordSettings("test-token"),
        )
        bot = DiscordBot(settings)
        bot.tree.sync = AsyncMock(return_value=[])

        await bot.setup_hook()

        names = {command.name for command in bot.tree.get_commands()}
        self.assertEqual(
            names,
            {
                "chat",
                "end",
                "help",
                "music_leave",
                "music_pause",
                "music_play",
                "music_queue",
                "music_resume",
                "music_skip",
                "music_stop",
            },
        )

        general_cog = bot.get_cog("GeneralCog")
        self.assertIsNotNone(general_cog)
        interaction = SimpleNamespace(
            response=SimpleNamespace(send_message=AsyncMock())
        )
        await general_cog.help_command.callback(general_cog, interaction)
        help_message = interaction.response.send_message.await_args.args[0]
        self.assertIn("`/music_play`", help_message)
        self.assertIn("`/music_leave`", help_message)
        await bot.close()
