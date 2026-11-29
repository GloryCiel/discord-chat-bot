"""Environment-backed application settings."""

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv


@dataclass(frozen=True)
class DiscordSettings:
    token: str


@dataclass(frozen=True)
class AiSettings:
    """AI chat settings. Chat is off when neither API key is set."""

    anthropic_api_key: str | None
    claude_model: str
    groq_api_key: str | None
    groq_model: str
    system_prompt: str
    timezone: str
    # Zero turns the per-user limit off.
    user_messages_per_minute: int


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number, got {raw!r}") from None


class Settings:
    """Load and validate all application settings from the environment."""

    def __init__(self) -> None:
        load_dotenv()

        self.discord = DiscordSettings(
            token=os.getenv("DISCORD_TOKEN", ""),
        )
        self.ai = AiSettings(
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY"),
            claude_model=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5"),
            groq_api_key=os.getenv("GROQ_API_KEY"),
            groq_model=os.getenv("GROQ_MODEL", "qwen/qwen3.6-27b"),
            system_prompt=os.getenv(
                "AI_SYSTEM_PROMPT",
                "You are a friendly Discord chatbot. Reply naturally in the "
                "user's language. Keep answers concise unless the user asks "
                "for detail.",
            ),
            timezone=os.getenv("AI_TIMEZONE", "Asia/Seoul"),
            user_messages_per_minute=_int_env("AI_USER_MESSAGES_PER_MINUTE", 10),
        )

    def validate(self) -> None:
        if not self.discord.token:
            raise ValueError("Discord token is required")
        try:
            ZoneInfo(self.ai.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                f"AI_TIMEZONE is not a known time zone: {self.ai.timezone!r}"
            ) from None
