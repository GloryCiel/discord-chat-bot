"""AI chat models shared by the chat service and its providers."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ChatReply:
    text: str
    # Name of the backup provider when the main one could not answer.
    fallback_provider: str | None = None


class ChatRefusedError(Exception):
    """The provider declined to answer this conversation."""


class ChatProviderUnavailableError(Exception):
    """The provider will keep failing for a while.

    Raised for causes a retry cannot fix: no credit left, a spend limit, or a
    rejected API key.
    """


class ChatCompletionClient(Protocol):
    """An AI provider that answers a conversation under a system prompt.

    ``messages`` holds only ``user`` and ``assistant`` turns; the system prompt
    is passed separately because providers disagree on where it goes.
    """

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply: ...
