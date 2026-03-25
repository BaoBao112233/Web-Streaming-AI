"""
WebSocket Voice Pipeline Handler
-----------------------------------
Message protocol (JSON, server → client):
  { "type": "transcript",  "text": "..." }        – STT result
  { "type": "token",       "text": "..." }        – streamed LLM token
  { "type": "llm_done",    "full_text": "..." }   – LLM stream complete
  { "type": "audio",       "data": "<base64>" }   – TTS audio chunk (mp3 base64)
  { "type": "tts_done" }                          – TTS finished
  { "type": "error",       "message": "..." }     – pipeline error

Message protocol (JSON, client → server):
  { "type": "audio_chunk", "data": "<base64>" }   – raw audio fragment (browser sends when VAD fires)
  { "type": "end_of_speech" }                     – client VAD signalled end of utterance
  { "type": "ping" }                              – keepalive
"""

import base64
import json
import logging
from fastapi import WebSocket, WebSocketDisconnect
from template.configs.environments import get_environment_variables
from template.voice.groq_stt import transcribe_audio
from template.voice.groq_llm import stream_llm_response
from template.voice.groq_tts import synthesize_speech

logger = logging.getLogger(__name__)
env = get_environment_variables()


async def _send(ws: WebSocket, payload: dict) -> None:
    """Helper – send JSON frame (ignores send errors on closed socket)."""
    try:
        await ws.send_json(payload)
    except Exception:
        pass


async def voice_pipeline_handler(websocket: WebSocket) -> None:
    """
    Main handler attached to the /ws/voice WebSocket endpoint.

    State machine per connection:
      IDLE        – waiting for audio_chunk frames
      COLLECTING  – buffering audio bytes
      PROCESSING  – running STT → LLM → TTS pipeline
    """
    await websocket.accept()
    logger.info("[WS] Client connected")

    audio_buffer: bytearray = bytearray()
    conversation_history: list[dict] = []

    try:
        while True:
            raw = await websocket.receive_text()
            msg: dict = json.loads(raw)
            msg_type: str = msg.get("type", "")

            # ── Keepalive ──────────────────────────────────────────────────
            if msg_type == "ping":
                await _send(websocket, {"type": "pong"})
                continue

            # ── Accumulate audio chunks ────────────────────────────────────
            if msg_type == "audio_chunk":
                data_b64: str = msg.get("data", "")
                if data_b64:
                    audio_buffer.extend(base64.b64decode(data_b64))
                continue

            # ── End-of-speech: run the pipeline ───────────────────────────
            if msg_type == "end_of_speech":
                if not audio_buffer:
                    await _send(websocket, {"type": "error", "message": "No audio received."})
                    continue

                # 1. STT ------------------------------------------------
                audio_bytes = bytes(audio_buffer)
                audio_buffer.clear()

                transcript = await transcribe_audio(
                    audio_bytes=audio_bytes,
                    api_key=env.GROQ_API_KEY,
                    model=env.GROQ_STT_MODEL,
                )

                if not transcript:
                    await _send(websocket, {"type": "error", "message": "Could not transcribe audio."})
                    continue

                await _send(websocket, {"type": "transcript", "text": transcript})

                # 2. LLM (streaming) ------------------------------------
                full_response = ""
                async for token in stream_llm_response(
                    user_text=transcript,
                    api_key=env.GROQ_API_KEY,
                    model=env.GROQ_LLM_MODEL,
                    conversation_history=conversation_history,
                ):
                    if token:
                        full_response += token
                        await _send(websocket, {"type": "token", "text": token})

                await _send(websocket, {"type": "llm_done", "full_text": full_response})

                # Update conversation history (keep last 20 turns)
                conversation_history.append({"role": "user", "content": transcript})
                conversation_history.append({"role": "assistant", "content": full_response})
                if len(conversation_history) > 20:
                    conversation_history = conversation_history[-20:]

                # 3. TTS ------------------------------------------------
                if full_response:
                    audio_out = await synthesize_speech(
                        text=full_response,
                        api_key=env.GROQ_API_KEY,
                        model=env.GROQ_TTS_MODEL,
                        voice=env.GROQ_TTS_VOICE,
                        response_format="mp3",
                    )
                    if audio_out:
                        # Chunk into 16 KB frames to avoid huge WS messages
                        chunk_size = 16 * 1024
                        for i in range(0, len(audio_out), chunk_size):
                            chunk = audio_out[i : i + chunk_size]
                            await _send(
                                websocket,
                                {
                                    "type": "audio",
                                    "data": base64.b64encode(chunk).decode(),
                                },
                            )
                    await _send(websocket, {"type": "tts_done"})

                continue

    except WebSocketDisconnect:
        logger.info("[WS] Client disconnected")
    except Exception as exc:
        logger.error(f"[WS] Unhandled error: {exc}", exc_info=True)
        await _send(websocket, {"type": "error", "message": str(exc)})
