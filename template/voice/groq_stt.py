"""
Groq Whisper Speech-to-Text
Accepts raw audio bytes (WAV 16kHz mono) and returns transcript text.
"""

import io
import logging
from groq import AsyncGroq

logger = logging.getLogger(__name__)


async def transcribe_audio(
    audio_bytes: bytes,
    api_key: str,
    model: str = "whisper-large-v3",
    language: str = "vi",  # default Vietnamese; Whisper auto-detects if omitted
) -> str:
    """
    Send audio bytes to Groq Whisper and return the transcript.

    Args:
        audio_bytes: Raw WAV audio (16 kHz, mono, 16-bit PCM).
        api_key: Groq API key.
        model: Whisper model name.
        language: BCP-47 language hint (e.g. "vi", "en"). Pass "" to auto-detect.

    Returns:
        Transcript string (empty string if nothing was detected).
    """
    if not audio_bytes:
        return ""

    client = AsyncGroq(api_key=api_key)

    # Groq expects a file-like object; wrap bytes in a BytesIO buffer
    audio_file = io.BytesIO(audio_bytes)
    audio_file.name = "audio.wav"  # Groq uses the filename extension for format detection

    try:
        kwargs: dict = dict(
            file=audio_file,
            model=model,
            response_format="text",
        )
        if language:
            kwargs["language"] = language

        response = await client.audio.transcriptions.create(**kwargs)

        # response is plain text when response_format="text"
        transcript = str(response).strip()
        logger.info(f"[STT] Transcript: {transcript!r}")
        return transcript

    except Exception as exc:
        logger.error(f"[STT] Groq Whisper error: {exc}", exc_info=True)
        return ""
