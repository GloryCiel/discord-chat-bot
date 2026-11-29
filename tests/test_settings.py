import os
import unittest
from unittest.mock import patch

from src.config.settings import Settings


def load_settings(environment: dict[str, str]) -> Settings:
    with (
        patch("src.config.settings.load_dotenv"),
        patch.dict(os.environ, environment, clear=True),
    ):
        return Settings()


class SettingsTests(unittest.TestCase):
    @patch("src.config.settings.load_dotenv")
    def test_parses_feature_settings(self, load_dotenv_mock) -> None:
        environment = {
            "DISCORD_TOKEN": "discord-token",
            "ANTHROPIC_API_KEY": "claude-key",
            "CLAUDE_MODEL": "claude-custom",
            "GROQ_API_KEY": "groq-key",
            "AI_TIMEZONE": "America/New_York",
            "AI_USER_MESSAGES_PER_MINUTE": "3",
        }
        with patch.dict(os.environ, environment, clear=True):
            settings = Settings()

        load_dotenv_mock.assert_called_once_with()
        self.assertEqual(settings.discord.token, "discord-token")
        self.assertEqual(settings.ai.anthropic_api_key, "claude-key")
        self.assertEqual(settings.ai.claude_model, "claude-custom")
        self.assertEqual(settings.ai.groq_api_key, "groq-key")
        self.assertEqual(settings.ai.timezone, "America/New_York")
        self.assertEqual(settings.ai.user_messages_per_minute, 3)
        settings.validate()

    def test_ai_settings_have_defaults(self) -> None:
        settings = load_settings({"DISCORD_TOKEN": "discord-token"})

        self.assertIsNone(settings.ai.anthropic_api_key)
        self.assertIsNone(settings.ai.groq_api_key)
        self.assertEqual(settings.ai.claude_model, "claude-sonnet-5-5")
        self.assertEqual(settings.ai.timezone, "Asia/Seoul")
        self.assertEqual(settings.ai.user_messages_per_minute, 10)
        settings.validate()

    def test_requires_discord_token(self) -> None:
        settings = load_settings({})

        with self.assertRaisesRegex(ValueError, "Discord token is required"):
            settings.validate()

    def test_rejects_unknown_time_zone(self) -> None:
        settings = load_settings(
            {"DISCORD_TOKEN": "discord-token", "AI_TIMEZONE": "Mars/Olympus"}
        )

        with self.assertRaisesRegex(ValueError, "AI_TIMEZONE"):
            settings.validate()

    def test_rejects_message_limit_that_is_not_a_number(self) -> None:
        with self.assertRaisesRegex(ValueError, "AI_USER_MESSAGES_PER_MINUTE"):
            load_settings({"AI_USER_MESSAGES_PER_MINUTE": "many"})
