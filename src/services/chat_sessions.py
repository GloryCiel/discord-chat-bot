"""User-scoped AI chat sessions and their conversation history."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from src.domain.chat import ChatCompletionClient, ChatRefusedError, ChatReply

logger = logging.getLogger(__name__)

# An exchange is one user message and the reply to it.
DEFAULT_MAX_EXCHANGES = 15
DEFAULT_KEPT_EXCHANGES = 10
REPLY_FAILED_MESSAGE = (
    "AI 응답을 만드는 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
)
REPLY_REFUSED_MESSAGE = "이 요청에는 답변할 수 없습니다."
SENT_TIME_NOTE = (
    "Each user message starts with the time it was sent, in square brackets. "
    "Use it when the date or time matters. Do not start your own replies with "
    "a time."
)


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
        clock: Callable[[], datetime],
        max_exchanges: int = DEFAULT_MAX_EXCHANGES,
        kept_exchanges: int = DEFAULT_KEPT_EXCHANGES,
    ):
        self._client = client
        self._system_prompt = f"{system_prompt}\n\n{SENT_TIME_NOTE}"
        self._clock = clock
        self._max_messages = max_exchanges * 2
        self._kept_messages = kept_exchanges * 2
        self._history: list[dict[str, str]] = []
        self._lock = asyncio.Lock()

    @property
    def history(self) -> list[dict[str, str]]:
        return list(self._history)

    async def reply(self, message: str) -> ChatReply:
        """Answer one user message, remembering the exchange on success."""
        # Why locked: each reply must see the previous exchange, so one user's
        # messages are answered one at a time.
        async with self._lock:
            # Why in the message, not the system prompt: the model needs the
            # current time, but a system prompt that changes every minute would
            # stop providers from reusing their cache of the conversation.
            sent_at = f"{self._clock():%Y-%m-%d %a %H:%M %Z}"
            turn = {"role": "user", "content": f"[{sent_at}] {message}"}
            try:
                reply = await self._client.complete(
                    self._system_prompt, [*self._history, turn]
                )
            except ChatRefusedError:
                # Not remembered: a declined message would get every later one
                # in this conversation declined too.
                return ChatReply(REPLY_REFUSED_MESSAGE)
            except Exception:
                logger.exception("AI response generation failed")
                return ChatReply(REPLY_FAILED_MESSAGE)
            self._history.extend([turn, {"role": "assistant", "content": reply.text}])
            # Why several exchanges at once: dropping the oldest on every reply
            # would change the start of each request and defeat provider caches.
            if len(self._history) > self._max_messages:
                self._history = self._history[-self._kept_messages :]
            return reply


class ChatSessionManager:
    """Open chat sessions, keyed by guild, channel and user."""

    def __init__(
        self,
        client: ChatCompletionClient | None,
        system_prompt: str,
        clock: Callable[[], datetime],
    ):
        self._client = client
        self._system_prompt = system_prompt
        self._clock = clock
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
            self._sessions[key] = ChatSession(
                self._client, self._system_prompt, self._clock
            )

    def stop(self, key: ChatSessionKey) -> bool:
        """Close a session and drop its history; False if none was open."""
        return self._sessions.pop(key, None) is not None

    def get(self, key: ChatSessionKey) -> ChatSession | None:
        return self._sessions.get(key)
