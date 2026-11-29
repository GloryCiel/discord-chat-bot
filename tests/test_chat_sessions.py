import asyncio
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from src.domain.chat import ChatRefusedError, ChatReply
from src.services.chat_sessions import (
    REPLY_FAILED_MESSAGE,
    REPLY_REFUSED_MESSAGE,
    SENT_TIME_NOTE,
    ChatSession,
    ChatSessionKey,
    ChatSessionManager,
)

SENT_AT = "[2026-11-29 Sun 15:30 KST]"


def fixed_clock() -> datetime:
    return datetime(2026, 11, 29, 15, 30, tzinfo=ZoneInfo("Asia/Seoul"))


class FakeChatClient:
    def __init__(self):
        self.reply = ChatReply("assistant-response")
        self.requests: list[tuple[str, list[dict[str, str]]]] = []

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        self.requests.append((system_prompt, messages))
        return self.reply


class ConcurrentChatClient:
    def __init__(self):
        self.active_requests = 0
        self.max_active_requests = 0

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        self.active_requests += 1
        self.max_active_requests = max(self.max_active_requests, self.active_requests)
        await asyncio.sleep(0.01)
        self.active_requests -= 1
        return ChatReply(f"reply-{messages[-1]['content']}")


class RaisingChatClient:
    def __init__(self, error: Exception):
        self.error = error

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        raise self.error


class ChatSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_successful_response_is_added_to_history(self) -> None:
        client = FakeChatClient()
        session = ChatSession(client, "system-prompt", fixed_clock)

        reply = await session.reply("hello")

        self.assertEqual(reply, ChatReply("assistant-response"))
        self.assertEqual(
            session.history,
            [
                {"role": "user", "content": f"{SENT_AT} hello"},
                {"role": "assistant", "content": "assistant-response"},
            ],
        )

    async def test_request_explains_the_sent_time_and_carries_it(self) -> None:
        client = FakeChatClient()
        session = ChatSession(client, "system-prompt", fixed_clock)

        await session.reply("hello")

        system_prompt, messages = client.requests[0]
        self.assertEqual(system_prompt, f"system-prompt\n\n{SENT_TIME_NOTE}")
        self.assertEqual(messages, [{"role": "user", "content": f"{SENT_AT} hello"}])

    async def test_earlier_exchanges_are_sent_with_the_next_message(self) -> None:
        client = FakeChatClient()
        session = ChatSession(client, "system-prompt", fixed_clock)

        await session.reply("first")
        await session.reply("second")

        self.assertEqual(
            [item["content"] for item in client.requests[1][1]],
            [f"{SENT_AT} first", "assistant-response", f"{SENT_AT} second"],
        )

    async def test_concurrent_messages_are_processed_in_order(self) -> None:
        client = ConcurrentChatClient()
        session = ChatSession(client, "system-prompt", fixed_clock)

        await asyncio.gather(session.reply("first"), session.reply("second"))

        self.assertEqual(client.max_active_requests, 1)
        self.assertEqual(
            [item["content"] for item in session.history],
            [
                f"{SENT_AT} first",
                f"reply-{SENT_AT} first",
                f"{SENT_AT} second",
                f"reply-{SENT_AT} second",
            ],
        )

    async def test_failed_response_is_reported_and_not_remembered(self) -> None:
        client = RaisingChatClient(RuntimeError("provider is down"))
        session = ChatSession(client, "system-prompt", fixed_clock)

        with self.assertLogs("src.services.chat_sessions", level="ERROR"):
            reply = await session.reply("hello")

        self.assertEqual(reply, ChatReply(REPLY_FAILED_MESSAGE))
        self.assertEqual(session.history, [])

    async def test_refused_message_is_reported_and_not_remembered(self) -> None:
        session = ChatSession(
            RaisingChatClient(ChatRefusedError()), "system-prompt", fixed_clock
        )

        reply = await session.reply("hello")

        self.assertEqual(reply, ChatReply(REPLY_REFUSED_MESSAGE))
        self.assertEqual(session.history, [])

    async def test_backup_provider_name_is_passed_through(self) -> None:
        client = FakeChatClient()
        client.reply = ChatReply("assistant-response", fallback_provider="Groq")
        session = ChatSession(client, "system-prompt", fixed_clock)

        reply = await session.reply("hello")

        self.assertEqual(reply.fallback_provider, "Groq")

    async def test_full_history_drops_its_oldest_exchanges_together(self) -> None:
        client = FakeChatClient()
        session = ChatSession(
            client, "system-prompt", fixed_clock, max_exchanges=3, kept_exchanges=1
        )

        for text in ("first", "second", "third"):
            await session.reply(text)
        self.assertEqual(len(session.history), 6)

        await session.reply("fourth")

        self.assertEqual(
            [item["content"] for item in session.history],
            [f"{SENT_AT} fourth", "assistant-response"],
        )


class ChatSessionManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = ChatSessionManager(FakeChatClient(), "test-prompt", fixed_clock)
        self.first = ChatSessionKey(1, 10, 100)
        self.second = ChatSessionKey(1, 10, 200)

    def test_sessions_are_isolated_by_user(self) -> None:
        self.manager.start(self.first)

        self.assertIsNotNone(self.manager.get(self.first))
        self.assertIsNone(self.manager.get(self.second))

    def test_stopping_one_session_does_not_stop_another(self) -> None:
        self.manager.start(self.first)
        self.manager.start(self.second)

        stopped = self.manager.stop(self.first)

        self.assertTrue(stopped)
        self.assertIsNone(self.manager.get(self.first))
        self.assertIsNotNone(self.manager.get(self.second))

    def test_stopping_without_a_session_reports_false(self) -> None:
        self.assertFalse(self.manager.stop(self.first))

    def test_starting_again_keeps_the_open_session(self) -> None:
        self.manager.start(self.first)
        session = self.manager.get(self.first)

        self.manager.start(self.first)

        self.assertIs(self.manager.get(self.first), session)

    def test_session_started_after_a_stop_is_new(self) -> None:
        self.manager.start(self.first)
        session = self.manager.get(self.first)
        self.manager.stop(self.first)

        self.manager.start(self.first)

        self.assertIsNot(self.manager.get(self.first), session)

    def test_manager_without_a_client_is_disabled(self) -> None:
        manager = ChatSessionManager(None, "test-prompt", fixed_clock)

        self.assertFalse(manager.enabled)
        with self.assertRaisesRegex(RuntimeError, "not configured"):
            manager.start(self.first)
