import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from src.cogs.ai_chat import AiChatCog
from src.services.chat_sessions import ChatSessionKey, ChatSessionManager


class FakeChatClient:
    def __init__(self, response: str = "assistant-response"):
        self.response = response
        self.received: list[str] = []

    async def complete(self, system_prompt: str, messages: list[dict[str, str]]) -> str:
        self.received.append(messages[-1]["content"])
        return self.response


def make_message(content: str, *, user_id: int = 100, bot: bool = False):
    return SimpleNamespace(
        content=content,
        author=SimpleNamespace(id=user_id, bot=bot),
        guild=SimpleNamespace(id=1),
        # MagicMock supplies the async context manager that typing() returns.
        channel=SimpleNamespace(id=10, typing=MagicMock(), send=AsyncMock()),
        reply=AsyncMock(),
    )


class AiChatCogTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.client = FakeChatClient()
        self.sessions = ChatSessionManager(self.client, "test-prompt")
        self.cog = AiChatCog(self.sessions)
        self.key = ChatSessionKey(1, 10, 100)
        self.interaction = SimpleNamespace(
            guild_id=1,
            channel_id=10,
            user=SimpleNamespace(id=100),
            response=SimpleNamespace(send_message=AsyncMock()),
        )

    async def test_chat_command_opens_a_session(self) -> None:
        await AiChatCog.chat.callback(self.cog, self.interaction)

        self.assertIsNotNone(self.sessions.get(self.key))
        self.interaction.response.send_message.assert_awaited_once_with(
            "이 채널에서 AI와 대화할 수 있습니다. 종료하려면 /end를 입력하세요."
        )

    async def test_chat_command_reports_disabled_ai(self) -> None:
        sessions = ChatSessionManager(None, "test-prompt")
        cog = AiChatCog(sessions)

        await AiChatCog.chat.callback(cog, self.interaction)

        self.assertIsNone(sessions.get(self.key))
        self.assertTrue(
            self.interaction.response.send_message.await_args.kwargs["ephemeral"]
        )

    async def test_direct_message_session_uses_guild_zero(self) -> None:
        self.interaction.guild_id = None

        await AiChatCog.chat.callback(self.cog, self.interaction)

        self.assertIsNotNone(self.sessions.get(ChatSessionKey(0, 10, 100)))

    async def test_end_command_closes_the_session(self) -> None:
        self.sessions.start(self.key)

        await AiChatCog.end.callback(self.cog, self.interaction)

        self.assertIsNone(self.sessions.get(self.key))
        self.interaction.response.send_message.assert_awaited_once_with(
            "AI와의 대화가 종료되었습니다. 다시 시작하려면 /chat을 입력하세요."
        )

    async def test_end_command_without_a_session_says_so(self) -> None:
        await AiChatCog.end.callback(self.cog, self.interaction)

        self.interaction.response.send_message.assert_awaited_once_with(
            "이 채널에서 활성화된 AI 대화가 없습니다."
        )

    async def test_message_in_a_session_gets_a_reply(self) -> None:
        self.sessions.start(self.key)
        message = make_message("hello")

        await self.cog.on_message(message)

        self.assertEqual(self.client.received, ["hello"])
        message.reply.assert_awaited_once_with("assistant-response")
        message.channel.send.assert_not_awaited()

    async def test_long_reply_continues_in_the_channel(self) -> None:
        self.client.response = "a" * 1900 + "b" * 10
        self.sessions.start(self.key)
        message = make_message("hello")

        await self.cog.on_message(message)

        message.reply.assert_awaited_once_with("a" * 1900)
        message.channel.send.assert_awaited_once_with("b" * 10)

    async def test_messages_outside_a_session_are_ignored(self) -> None:
        self.sessions.start(self.key)
        ignored = [
            make_message("hello", user_id=200),
            make_message("hello", bot=True),
            make_message("/hello"),
        ]

        for message in ignored:
            await self.cog.on_message(message)

        self.assertEqual(self.client.received, [])
        for message in ignored:
            message.reply.assert_not_awaited()
