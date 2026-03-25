/**
 * useVoiceWebSocket
 * -----------------
 * Manages the WebSocket connection to the FastAPI /ws/voice endpoint.
 *
 * Outbound frames (JSON):
 *   { type: "audio_chunk",  data: "<base64 WAV>" }
 *   { type: "end_of_speech" }
 *   { type: "ping" }
 *
 * Inbound frames (JSON):
 *   { type: "transcript",  text }
 *   { type: "token",       text }
 *   { type: "llm_done",    full_text }
 *   { type: "audio",       data: "<base64 mp3 chunk>" }
 *   { type: "tts_done" }
 *   { type: "error",       message }
 */

import { useCallback, useEffect, useRef, useState } from "react";

export type PipelineStatus =
  | "idle"
  | "connecting"
  | "listening"
  | "transcribing"
  | "thinking"
  | "speaking"
  | "error";

export interface VoiceWsOptions {
  url: string;
  onTranscript?: (text: string) => void;
  onToken?: (token: string) => void;
  onLlmDone?: (fullText: string) => void;
  onAudioChunk?: (base64mp3: string) => void;
  onTtsDone?: () => void;
  onError?: (msg: string) => void;
  onStatusChange?: (status: PipelineStatus) => void;
}

export function useVoiceWebSocket(opts: VoiceWsOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const pingRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const [status, setStatus] = useState<PipelineStatus>("idle");

  const emit = useCallback(
    (s: PipelineStatus) => {
      setStatus(s);
      opts.onStatusChange?.(s);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    []
  );

  const connect = useCallback(() => {
    if (wsRef.current) wsRef.current.close();
    emit("connecting");

    const ws = new WebSocket(opts.url);
    ws.binaryType = "arraybuffer";
    wsRef.current = ws;

    ws.onopen = () => {
      emit("listening");
      // Keepalive every 20 s
      pingRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 20_000);
    };

    ws.onmessage = (event: MessageEvent) => {
      let msg: Record<string, unknown>;
      try {
        msg = JSON.parse(event.data as string);
      } catch {
        return;
      }

      switch (msg.type) {
        case "transcript":
          emit("thinking");
          opts.onTranscript?.(msg.text as string);
          break;
        case "token":
          opts.onToken?.(msg.text as string);
          break;
        case "llm_done":
          emit("speaking");
          opts.onLlmDone?.(msg.full_text as string);
          break;
        case "audio":
          opts.onAudioChunk?.(msg.data as string);
          break;
        case "tts_done":
          emit("listening");
          opts.onTtsDone?.();
          break;
        case "error":
          emit("error");
          opts.onError?.(msg.message as string);
          break;
        default:
          break;
      }
    };

    ws.onerror = () => emit("error");

    ws.onclose = () => {
      emit("idle");
      if (pingRef.current) clearInterval(pingRef.current);
    };
  }, [opts, emit]);

  const disconnect = useCallback(() => {
    wsRef.current?.close();
  }, []);

  /** Send a complete speech utterance (base64-encoded WAV). */
  const sendSpeech = useCallback((base64Wav: string) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "audio_chunk", data: base64Wav }));
    ws.send(JSON.stringify({ type: "end_of_speech" }));
  }, []);

  useEffect(() => () => disconnect(), [disconnect]);

  return { status, connect, disconnect, sendSpeech };
}
