"""User-scoped AI chat sessions and their conversation history."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Protocol

logger = logging.getLogger(__name__)

DEFAULT_MAX_HISTORY_MESSAGES = 20
REPLY_FAILED_MESSAGE = (
    "AI 응답을 만드는 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
)


class ChatCompletionClient(Protocol):
    """An AI provider that answers a conversation under a system prompt.

    ``messages`` holds only ``user`` and ``assistant`` turns; the system prompt
    is passed separately because providers disagree on where it goes.
    """

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> str: ...


@dataclass(frozen=True)
class ChatSessionKey:
    guild_id: int
    channel_id: int
    user_id: int


class ChatSession:
    """One user's conversation in one channel."""

    def __init__(
        self,
        client: ChatCompletionClient,
        system_prompt: str,
        max_history_messages: int = DEFAULT_MAX_HISTORY_MESSAGES,
    ):
        self._client = client
        self._system_prompt = system_prompt
        self._max_history_messages = max_history_messages
        self._history: list[dict[str, str]] = []
        self._lock = asyncio.Lock()

    @property
    def history(self) -> list[dict[str, str]]:
        return list(self._history)

    async def reply(self, message: str) -> str:
        """Answer one user message, remembering the exchange on success."""
        # Why locked: each reply must see the previous exchange, so one user's
        # messages are answered one at a time.
        async with self._lock:
            turn = {"role": "user", "content": message}
            try:
                response = await self._client.complete(
                    self._system_prompt, [*self._history, turn]
                )
            except Exception:
                logger.exception("AI response generation failed")
                return REPLY_FAILED_MESSAGE
            self._history.extend([turn, {"role": "assistant", "content": response}])
            self._history = self._history[-self._max_history_messages :]
            return response


class ChatSessionManager:
    """Open chat sessions, keyed by guild, channel and user."""

    def __init__(self, client: ChatCompletionClient | None, system_prompt: str):
        self._client = client
        self._system_prompt = system_prompt
        self._sessions: dict[ChatSessionKey, ChatSession] = {}

    @property
    def enabled(self) -> bool:
        """Whether an AI provider is configured."""
        return self._client is not None

    def start(self, key: ChatSessionKey) -> None:
        """Open a session; one that is already open keeps its history."""
        if self._client is None:
            raise RuntimeError("AI chat is not configured")
        if key not in self._sessions:
            self._sessions[key] = ChatSession(self._client, self._system_prompt)

    def stop(self, key: ChatSessionKey) -> bool:
        """Close a session and drop its history; False if none was open."""
        return self._sessions.pop(key, None) is not None

    def get(self, key: ChatSessionKey) -> ChatSession | None:
        return self._sessions.get(key)
