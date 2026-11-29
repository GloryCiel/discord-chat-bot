"""Groq API adapter."""

from groq import AsyncGroq

from src.domain.chat import ChatReply


class GroqChatClient:
    def __init__(self, api_key: str, model: str):
        self._client = AsyncGroq(api_key=api_key)
        self._model = model

    async def complete(
        self, system_prompt: str, messages: list[dict[str, str]]
    ) -> ChatReply:
        completion = await self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": "system", "content": system_prompt}, *messages],
            temperature=0.7,
            max_tokens=1000,
            reasoning_format="hidden",
        )
        return ChatReply(
            completion.choices[0].message.content or "응답이 비어 있습니다."
        )
