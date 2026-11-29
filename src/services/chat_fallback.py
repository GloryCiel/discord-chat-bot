"""Answer with a backup AI provider when the main one cannot."""

import logging
import time
from collections.abc import Callable
from dataclasses import replace

from src.domain.chat import (
    ChatCompletionClient,
    ChatProviderUnavailableError,
    ChatRefusedError,
    ChatReply,
)

logger = logging.getLogger(__name__)

DEFAULT_PAUSE_SECONDS = 3600.0


class FallbackChatClient:
    """Try the primary provider first and fall back when it fails.

    A primary that reports itself unavailable (no credit, a spend limit, a bad
    key) is skipped for ``pause_seconds``, then tried again, so it comes back on
    its own once the account is usable.
    """

    def __init__(
        self,
        primary: ChatCompletionClient,
        fallback: ChatCompletionClient,
        fallback_name: str,
        pause_seconds: float = DEFAULT_PAUSE_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._primary = primary
        self._fallback = fallback
        self._fallback_name = fallback_name
        self._pause_seconds = pause_seconds
        self._clock = clock
        self._primary_paused_until = float("-inf")

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        if self._clock() >= self._primary_paused_until:
            try:
                return await self._primary.complete(system_prompt, messages)
            except ChatRefusedError:
                # A declined request must not be retried on another provider.
                raise
            except ChatProviderUnavailableError as error:
                self._primary_paused_until = self._clock() + self._pause_seconds
                logger.error(
                    "Main AI provider is unavailable (%s); using %s for the next "
                    "%d minutes",
                    error,
                    self._fallback_name,
                    self._pause_seconds // 60,
                )
            except Exception:
                logger.exception(
                    "Main AI provider failed; using %s for this reply",
                    self._fallback_name,
                )
        reply = await self._fallback.complete(system_prompt, messages)
        return replace(reply, fallback_provider=self._fallback_name)
