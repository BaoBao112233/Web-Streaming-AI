"""
Groq Llama streaming LLM
Yields text tokens one by one so the caller can forward them immediately.
"""

import logging
from typing import AsyncIterator
from groq import AsyncGroq

logger = logging.getLogger(__name__)

VOICE_SYSTEM_PROMPT = (
    "You are a Realtime Voice Assistant. Your traits:\n"
    "Conciseness: Give very short, direct answers (1-2 sentences) because the user is listening, not reading.\n"
    "Speed: Start your response immediately.\n"
    "Format: Do not use Markdown, bold, or lists, as they are hard for Text-to-Speech engines to read naturally.\n"
    "Language: Respond in the same language as the user (Vietnamese/English)."
)


async def stream_llm_response(
    user_text: str,
    api_key: str,
    model: str = "llama-3.3-70b-versatile",
    conversation_history: list[dict] | None = None,
) -> AsyncIterator[str]:
    """
    Stream Llama tokens from Groq.

    Args:
        user_text: The transcribed user utterance.
        api_key: Groq API key.
        model: Groq LLM model name.
        conversation_history: Optional list of prior {"role": ..., "content": ...} messages.

    Yields:
        Individual text token strings as they arrive.
    """
    client = AsyncGroq(api_key=api_key)

    messages: list[dict] = [{"role": "system", "content": VOICE_SYSTEM_PROMPT}]

    if conversation_history:
        messages.extend(conversation_history[-10:])  # keep last 10 turns to limit context

    messages.append({"role": "user", "content": user_text})

    try:
        stream = await client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            temperature=0.6,
            max_tokens=256,  # short answers – voice UX
        )

        async for chunk in stream:
            delta = chunk.choices[0].delta
            if delta and delta.content:
                yield delta.content

    except Exception as exc:
        logger.error(f"[LLM] Groq stream error: {exc}", exc_info=True)
        yield ""
