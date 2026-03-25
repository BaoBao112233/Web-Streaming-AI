"""
Groq PlayAI Text-to-Speech
Converts a full text string to audio bytes (opus/mp3) via Groq TTS API.
"""

import logging
from groq import AsyncGroq

logger = logging.getLogger(__name__)


async def synthesize_speech(
    text: str,
    api_key: str,
    model: str = "playai-tts",
    voice: str = "Fritz-PlayAI",
    response_format: str = "mp3",
) -> bytes:
    """
    Call Groq TTS and return raw audio bytes.

    Args:
        text: The text to synthesise.
        api_key: Groq API key.
        model: TTS model (e.g. "playai-tts", "playai-tts-arabic").
        voice: Voice ID (e.g. "Fritz-PlayAI", "Aaliyah-PlayAI").
        response_format: Audio container format – "mp3" or "opus".

    Returns:
        Raw audio bytes ready to stream to the browser.
    """
    if not text.strip():
        return b""

    client = AsyncGroq(api_key=api_key)

    try:
        response = await client.audio.speech.create(
            model=model,
            voice=voice,
            input=text,
            response_format=response_format,
        )
        # AsyncGroq returns the content via .read()
        audio_bytes: bytes = response.read()
        logger.info(f"[TTS] Synthesised {len(audio_bytes)} bytes for text: {text[:60]!r}")
        return audio_bytes

    except Exception as exc:
        logger.error(f"[TTS] Groq TTS error: {exc}", exc_info=True)
        return b""
