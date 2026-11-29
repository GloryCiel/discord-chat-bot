import asyncio
import unittest

from src.services.chat_sessions import (
    REPLY_FAILED_MESSAGE,
    ChatSession,
    ChatSessionKey,
    ChatSessionManager,
)


class FakeChatClient:
    def __init__(self):
        self.requests: list[tuple[str, list[dict[str, str]]]] = []

    async def complete(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        self.requests.append((system_prompt, messages))
        return "assistant-response"


class ConcurrentChatClient:
    def __init__(self):
        self.active_requests = 0
        self.max_active_requests = 0

    async def complete(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        self.active_requests += 1
        self.max_active_requests = max(self.max_active_requests, self.active_requests)
        await asyncio.sleep(0.01)
        self.active_requests -= 1
        return f"reply-{messages[-1]['content']}"


class FailingChatClient:
    async def complete(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        raise RuntimeError("provider is down")


class ChatSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_successful_response_is_added_to_history(self) -> None:
        client = FakeChatClient()
        session = ChatSession(client, "system-prompt")

        response = await session.reply("hello")

        self.assertEqual(response, "assistant-response")
        self.assertEqual(
            session.history,
            [
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": "assistant-response"},
            ],
        )
        self.assertEqual(
            client.requests,
            [("system-prompt", [{"role": "user", "content": "hello"}])],
        )

    async def test_earlier_exchanges_are_sent_with_the_next_message(self) -> None:
        client = FakeChatClient()
        session = ChatSession(client, "system-prompt")

        await session.reply("first")
        await session.reply("second")

        self.assertEqual(
            [item["content"] for item in client.requests[1][1]],
            ["first", "assistant-response", "second"],
        )

    async def test_concurrent_messages_are_processed_in_order(self) -> None:
        client = ConcurrentChatClient()
        session = ChatSession(client, "system-prompt")

        await asyncio.gather(session.reply("first"), session.reply("second"))

        self.assertEqual(client.max_active_requests, 1)
        self.assertEqual(
            [item["content"] for item in session.history],
            ["first", "reply-first", "second", "reply-second"],
        )

    async def test_failed_response_is_reported_and_not_remembered(self) -> None:
        session = ChatSession(FailingChatClient(), "system-prompt")

        with self.assertLogs("src.services.chat_sessions", level="ERROR"):
            response = await session.reply("hello")

        self.assertEqual(response, REPLY_FAILED_MESSAGE)
        self.assertEqual(session.history, [])

    async def test_history_keeps_only_the_most_recent_messages(self) -> None:
        session = ChatSession(FakeChatClient(), "system-prompt", max_history_messages=2)

        await session.reply("first")
        await session.reply("second")

        self.assertEqual(
            [item["content"] for item in session.history],
            ["second", "assistant-response"],
        )


class ChatSessionManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = ChatSessionManager(FakeChatClient(), "test-prompt")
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
        manager = ChatSessionManager(None, "test-prompt")

        self.assertFalse(manager.enabled)
        with self.assertRaisesRegex(RuntimeError, "not configured"):
            manager.start(self.first)
