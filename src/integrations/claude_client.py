"""Claude API adapter."""

import logging

import anthropic

from src.domain.chat import ChatProviderUnavailableError, ChatRefusedError, ChatReply

logger = logging.getLogger(__name__)

# Thinking counts toward this limit as well as the visible reply.
MAX_TOKENS = 4096
REQUEST_TIMEOUT_SECONDS = 60.0
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"
EMPTY_REPLY_MESSAGE = "응답이 비어 있습니다."


def _stays_unavailable(error: anthropic.APIStatusError) -> bool:
    """Whether the same request would fail again until the account is fixed."""
    if isinstance(
        error,
        (
            anthropic.AuthenticationError,
            anthropic.PermissionDeniedError,
            anthropic.PaymentRequiredError,
            anthropic.EnforcedSpendLimitReachedError,
            anthropic.ContractSpendLimitReachedError,
            anthropic.OrganizationOnHoldError,
        ),
    ):
        return True
    # Why the message: an empty credit balance arrives as a plain 400 with no
    # error code, so its wording is the only thing that identifies it.
    return (
        error.type == "billing_error"
        or "credit balance" in (error.api_message or "").lower()
    )


class ClaudeChatClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        client: anthropic.AsyncAnthropic | None = None,
    ):
        self._client = client or anthropic.AsyncAnthropic(
            api_key=api_key,
            timeout=REQUEST_TIMEOUT_SECONDS,
            max_retries=1,
        )
        self._model = model
        self._refusal_fallbacks = True

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        try:
            response = await self._create(system_prompt, messages)
        except anthropic.APIStatusError as error:
            if _stays_unavailable(error):
                raise ChatProviderUnavailableError(error.message) from error
            raise

        usage = response.usage
        logger.info(
            "Claude reply from %s: input=%s cache_read=%s cache_write=%s output=%s",
            response.model,
            usage.input_tokens,
            usage.cache_read_input_tokens,
            usage.cache_creation_input_tokens,
            usage.output_tokens,
        )
        # A refusal has empty or partial content, so check it before reading any.
        if response.stop_reason == "refusal":
            raise ChatRefusedError
        text = "".join(
            block.text for block in response.content if block.type == "text"
        ).strip()
        return ChatReply(text or EMPTY_REPLY_MESSAGE)

    async def _create(self, system_prompt: str, messages: list[dict[str, str]]):
        request = {
            "model": self._model,
            "max_tokens": MAX_TOKENS,
            "system": system_prompt,
            "messages": messages,
            # Low effort keeps chat replies quick; thinking cannot be turned off.
            "output_config": {"effort": "low"},
            # Caches the conversation so far, so the next message re-reads it cheaply.
            "cache_control": {"type": "ephemeral"},
        }
        if self._refusal_fallbacks:
            try:
                # Lets Anthropic retry a declined request on its recommended model.
                return await self._client.beta.messages.create(
                    **request, betas=[REFUSAL_FALLBACK_BETA], fallbacks="default"
                )
            except anthropic.BadRequestError as error:
                if "anthropic-beta" not in (error.api_message or ""):
                    raise
                # Why: without this an account that lacks the beta would fail every
                # request and never get an answer from Claude.
                logger.warning(
                    "Claude refusal fallbacks are not available for this API key; "
                    "continuing without them"
                )
                self._refusal_fallbacks = False
        return await self._client.beta.messages.create(**request)
