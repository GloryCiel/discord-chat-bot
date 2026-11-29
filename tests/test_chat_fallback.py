import unittest

from src.domain.chat import (
    ChatProviderUnavailableError,
    ChatRefusedError,
    ChatReply,
)
from src.services.chat_fallback import FallbackChatClient

MESSAGES = [{"role": "user", "content": "hello"}]


class ScriptedChatClient:
    """Answers with ``reply``, or raises ``error`` while one is set."""

    def __init__(self, reply: str, error: Exception | None = None):
        self.reply = reply
        self.error = error
        self.calls = 0

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return ChatReply(self.reply)


class FallbackChatClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.now = 0.0
        self.primary = ScriptedChatClient("from-primary")
        self.backup = ScriptedChatClient("from-backup")
        self.client = FallbackChatClient(
            self.primary,
            self.backup,
            fallback_name="Backup",
            pause_seconds=3600.0,
            clock=lambda: self.now,
        )

    async def test_working_primary_answers_alone(self) -> None:
        reply = await self.client.complete("prompt", MESSAGES)

        self.assertEqual(reply, ChatReply("from-primary"))
        self.assertEqual(self.backup.calls, 0)

    async def test_failing_primary_is_covered_for_one_reply(self) -> None:
        self.primary.error = RuntimeError("overloaded")

        with self.assertLogs("src.services.chat_fallback", level="ERROR"):
            reply = await self.client.complete("prompt", MESSAGES)

        self.assertEqual(reply, ChatReply("from-backup", fallback_provider="Backup"))

        self.primary.error = None
        reply = await self.client.complete("prompt", MESSAGES)

        self.assertEqual(reply, ChatReply("from-primary"))

    async def test_unavailable_primary_is_skipped_until_the_pause_ends(self) -> None:
        self.primary.error = ChatProviderUnavailableError("credit balance is too low")

        with self.assertLogs("src.services.chat_fallback", level="ERROR"):
            await self.client.complete("prompt", MESSAGES)
        self.now = 3599.0
        reply = await self.client.complete("prompt", MESSAGES)

        self.assertEqual(reply.fallback_provider, "Backup")
        self.assertEqual(self.primary.calls, 1)

        self.primary.error = None
        self.now = 3600.0
        reply = await self.client.complete("prompt", MESSAGES)

        self.assertEqual(reply, ChatReply("from-primary"))
        self.assertEqual(self.primary.calls, 2)

    async def test_refusal_is_not_sent_to_the_backup(self) -> None:
        self.primary.error = ChatRefusedError()

        with self.assertRaises(ChatRefusedError):
            await self.client.complete("prompt", MESSAGES)

        self.assertEqual(self.backup.calls, 0)

    async def test_failure_of_both_providers_is_raised(self) -> None:
        self.primary.error = RuntimeError("overloaded")
        self.backup.error = RuntimeError("also down")

        with (
            self.assertLogs("src.services.chat_fallback", level="ERROR"),
            self.assertRaisesRegex(RuntimeError, "also down"),
        ):
            await self.client.complete("prompt", MESSAGES)
