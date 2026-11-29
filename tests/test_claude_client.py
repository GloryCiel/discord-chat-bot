import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import anthropic
import httpx2
from anthropic.types.beta import BetaMessage

from src.domain.chat import ChatProviderUnavailableError, ChatRefusedError, ChatReply
from src.integrations.claude_client import (
    EMPTY_REPLY_MESSAGE,
    MAX_TOKENS,
    REFUSAL_FALLBACK_BETA,
    ClaudeChatClient,
)

MESSAGES = [{"role": "user", "content": "hello"}]
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def make_response(content: list[dict], stop_reason: str = "end_turn") -> BetaMessage:
    return BetaMessage.model_validate(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": "claude-test",
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
    )


def make_error(
    error_class: type[anthropic.APIStatusError],
    status: int,
    error_type: str,
    message: str,
    error_code: str | None = None,
) -> anthropic.APIStatusError:
    error = {"type": error_type, "message": message}
    if error_code:
        error["details"] = {"error_code": error_code}
    body = {"type": "error", "error": error}
    response = httpx2.Response(status, request=REQUEST, json=body)
    return error_class(message, response=response, body=body)


BETA_NOT_ENABLED = make_error(
    anthropic.BadRequestError,
    400,
    "invalid_request_error",
    f"Unexpected value(s) `{REFUSAL_FALLBACK_BETA}` for the `anthropic-beta` header.",
)


class ClaudeChatClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.create = AsyncMock(
            return_value=make_response([{"type": "text", "text": "hi there"}])
        )
        sdk_client = SimpleNamespace(
            beta=SimpleNamespace(messages=SimpleNamespace(create=self.create))
        )
        self.client = ClaudeChatClient("test-key", "claude-test", client=sdk_client)

    async def test_request_carries_the_conversation_and_chat_settings(self) -> None:
        reply = await self.client.complete("system-prompt", MESSAGES)

        self.assertEqual(reply, ChatReply("hi there"))
        self.create.assert_awaited_once_with(
            model="claude-test",
            max_tokens=MAX_TOKENS,
            system="system-prompt",
            messages=MESSAGES,
            output_config={"effort": "low"},
            cache_control={"type": "ephemeral"},
            betas=[REFUSAL_FALLBACK_BETA],
            fallbacks="default",
        )

    async def test_reply_is_the_text_blocks_without_thinking(self) -> None:
        self.create.return_value = make_response(
            [
                {"type": "thinking", "thinking": "", "signature": "sig"},
                {"type": "text", "text": "first "},
                {"type": "text", "text": "second\n"},
            ]
        )

        reply = await self.client.complete("system-prompt", MESSAGES)

        self.assertEqual(reply, ChatReply("first second"))

    async def test_reply_without_text_gets_a_placeholder(self) -> None:
        self.create.return_value = make_response([], stop_reason="max_tokens")

        reply = await self.client.complete("system-prompt", MESSAGES)

        self.assertEqual(reply, ChatReply(EMPTY_REPLY_MESSAGE))

    async def test_refusal_is_raised_instead_of_returning_partial_text(self) -> None:
        self.create.return_value = make_response(
            [{"type": "text", "text": "partial"}], stop_reason="refusal"
        )

        with self.assertRaises(ChatRefusedError):
            await self.client.complete("system-prompt", MESSAGES)

    async def test_account_problems_mark_claude_unavailable(self) -> None:
        errors = [
            make_error(
                anthropic.BadRequestError,
                400,
                "invalid_request_error",
                "Your credit balance is too low to access the Anthropic API.",
            ),
            make_error(anthropic.PaymentRequiredError, 402, "billing_error", "unpaid"),
            make_error(
                anthropic.EnforcedSpendLimitReachedError,
                429,
                "rate_limit_error",
                "spend limit reached",
                error_code="enforced_spend_limit_reached",
            ),
            make_error(
                anthropic.AuthenticationError,
                401,
                "authentication_error",
                "invalid x-api-key",
            ),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                self.create.side_effect = error

                with self.assertRaises(ChatProviderUnavailableError):
                    await self.client.complete("system-prompt", MESSAGES)

    async def test_passing_problems_are_raised_unchanged(self) -> None:
        errors = [
            make_error(anthropic.OverloadedError, 529, "overloaded_error", "busy"),
            make_error(anthropic.RateLimitError, 429, "rate_limit_error", "slow down"),
            make_error(
                anthropic.BadRequestError, 400, "invalid_request_error", "bad input"
            ),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                self.create.side_effect = error

                with self.assertRaises(type(error)) as raised:
                    await self.client.complete("system-prompt", MESSAGES)

                self.assertIs(raised.exception, error)

    async def test_missing_refusal_fallback_beta_is_dropped_for_good(self) -> None:
        answer = make_response([{"type": "text", "text": "hi there"}])
        self.create.side_effect = [BETA_NOT_ENABLED, answer, answer]

        with self.assertLogs("src.integrations.claude_client", level="WARNING"):
            first = await self.client.complete("system-prompt", MESSAGES)
        second = await self.client.complete("system-prompt", MESSAGES)

        self.assertEqual(first, ChatReply("hi there"))
        self.assertEqual(second, ChatReply("hi there"))
        self.assertEqual(self.create.await_count, 3)
        for call in self.create.await_args_list[1:]:
            self.assertNotIn("betas", call.kwargs)
            self.assertNotIn("fallbacks", call.kwargs)
