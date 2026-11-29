import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from src.bot.bot import DiscordBot, build_chat_client
from src.config.settings import AiSettings, DiscordSettings
from src.integrations.groq_client import GroqChatClient


class BuildChatClientTests(unittest.TestCase):
    def test_no_api_key_disables_ai_chat(self) -> None:
        settings = AiSettings(None, "test-model", "test-prompt")

        self.assertIsNone(build_chat_client(settings))

    def test_api_key_selects_groq(self) -> None:
        settings = AiSettings("test-key", "test-model", "test-prompt")

        self.assertIsInstance(build_chat_client(settings), GroqChatClient)


class BotCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_registers_expected_commands(self) -> None:
        settings = SimpleNamespace(
            ai=AiSettings(None, "test-model", "test-prompt"),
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
