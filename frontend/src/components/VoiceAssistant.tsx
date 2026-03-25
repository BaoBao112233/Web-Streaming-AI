"use client";

/**
 * VoiceAssistant
 * --------------
 * Full pipeline:
 *   Browser Mic → VAD (@ricky0123/vad-web)
 *   → Base64 WAV (16 kHz) → WebSocket → Groq Whisper STT
 *   → Groq Llama 3.3 (stream) → Groq TTS → Browser AudioContext
 */

import { useEffect, useRef, useState } from "react";
import { useMicVAD } from "@ricky0123/vad-react";
import { pcmToBase64Wav } from "@/lib/audioUtils";
import { useVoiceWebSocket, PipelineStatus } from "@/hooks/useVoiceWebSocket";
import { useAudioPlayer } from "@/hooks/useAudioPlayer";
import { AudioVisualizer } from "@/components/AudioVisualizer";

const WS_URL =
  process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:5555/ws/voice";

const STATUS_LABELS: Record<PipelineStatus, string> = {
  idle: "Nhấn micro để bắt đầu",
  connecting: "Đang kết nối...",
  listening: "Đang nghe...",
  transcribing: "Đang nhận dạng giọng nói...",
  thinking: "Đang suy nghĩ...",
  speaking: "Đang trả lời...",
  error: "Lỗi kết nối – thử lại",
};

const STATUS_COLORS: Record<PipelineStatus, string> = {
  idle: "#94a3b8",
  connecting: "#f59e0b",
  listening: "#22c55e",
  transcribing: "#3b82f6",
  thinking: "#8b5cf6",
  speaking: "#ec4899",
  error: "#ef4444",
};

export default function VoiceAssistant() {
  const [transcript, setTranscript] = useState<string>("");
  const [response, setResponse] = useState<string>("");
  const [status, setStatus] = useState<PipelineStatus>("idle");
  const [isActive, setIsActive] = useState(false);
  const micAnalyserRef = useRef<AnalyserNode | null>(null);
  const micCtxRef = useRef<AudioContext | null>(null);

  // Audio player for TTS output
  const { enqueue, flush, isPlaying, analyserNode: ttsAnalyserRef } = useAudioPlayer();

  // WebSocket pipeline
  const { connect, disconnect, sendSpeech } = useVoiceWebSocket({
    url: WS_URL,
    onTranscript: (text) => {
      setTranscript(text);
      setResponse("");
    },
    onToken: (token) => setResponse((prev) => prev + token),
    onLlmDone: () => {/* response already accumulated via onToken */},
    onAudioChunk: (b64) => enqueue(b64),
    onTtsDone: () => flush(),
    onError: (msg) => console.error("[WS Error]", msg),
    onStatusChange: setStatus,
  });

  // VAD – fires when the user finishes speaking
  const vad = useMicVAD({
    startOnLoad: false,
    // Points to ONNX & worklet assets copied to /public during `next build`
    baseAssetPath: "/",
    onnxWASMBasePath: "/",
    model: "legacy",
    onSpeechEnd: (audio: Float32Array) => {
      // audio comes at 16 kHz from vad-web, no resampling needed
      const b64Wav = pcmToBase64Wav(audio, 16_000);
      setStatus("transcribing");
      sendSpeech(b64Wav);
    },
  });

  // Set up mic analyser for visualizer while VAD is active
  useEffect(() => {
    if (!isActive) {
      micCtxRef.current?.close();
      micCtxRef.current = null;
      micAnalyserRef.current = null;
      return;
    }
    (async () => {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const audioCtx = new AudioContext();
        micCtxRef.current = audioCtx;
        const src = audioCtx.createMediaStreamSource(stream);
        const analyser = audioCtx.createAnalyser();
        analyser.fftSize = 256;
        src.connect(analyser);
        micAnalyserRef.current = analyser;
      } catch {
        console.warn("[Mic] Could not build mic analyser");
      }
    })();
    return () => {
      micCtxRef.current?.close();
      micCtxRef.current = null;
    };
  }, [isActive]);

  const handleToggle = () => {
    if (!isActive) {
      setIsActive(true);
      connect();
      vad.start();
      setTranscript("");
      setResponse("");
    } else {
      setIsActive(false);
      vad.pause();
      disconnect();
      setStatus("idle");
    }
  };

  const dotColor = STATUS_COLORS[status];
  const label = STATUS_LABELS[status];
  const showMicViz = isActive && status === "listening";
  const showTtsViz = isPlaying;

  return (
    <div className="min-h-screen bg-gray-950 text-white flex flex-col items-center justify-center p-6 gap-8">
      {/* Title */}
      <h1 className="text-3xl font-bold tracking-tight">
        🎙️ Real-time Voice AI
      </h1>

      {/* Status badge */}
      <div className="flex items-center gap-2 text-sm font-medium">
        <span
          className="w-2.5 h-2.5 rounded-full animate-pulse"
          style={{ background: dotColor }}
        />
        <span style={{ color: dotColor }}>{label}</span>
      </div>

      {/* Mic visualizer */}
      <div className="w-full max-w-md">
        <p className="text-xs text-gray-500 mb-1">Mic Input</p>
        <AudioVisualizer
          analyserNode={micAnalyserRef}
          active={showMicViz}
          color="#22c55e"
        />
      </div>

      {/* TTS visualizer */}
      <div className="w-full max-w-md">
        <p className="text-xs text-gray-500 mb-1">AI Output</p>
        <AudioVisualizer
          analyserNode={ttsAnalyserRef}
          active={showTtsViz}
          color="#6366f1"
        />
      </div>

      {/* Toggle button */}
      <button
        onClick={handleToggle}
        className="relative w-20 h-20 rounded-full font-bold text-lg transition-all duration-200 shadow-lg"
        style={{
          background: isActive
            ? "radial-gradient(circle, #ef4444, #b91c1c)"
            : "radial-gradient(circle, #6366f1, #4338ca)",
          boxShadow: isActive
            ? "0 0 0 8px #ef444433"
            : "0 0 0 8px #6366f133",
        }}
        aria-label={isActive ? "Stop" : "Start"}
      >
        {isActive ? "⏹" : "🎙"}
      </button>

      {/* Transcript */}
      {transcript && (
        <div className="w-full max-w-lg bg-gray-900 rounded-2xl p-4 border border-gray-800">
          <p className="text-xs text-gray-500 mb-1">Bạn nói:</p>
          <p className="text-base text-white">{transcript}</p>
        </div>
      )}

      {/* LLM response */}
      {response && (
        <div className="w-full max-w-lg bg-indigo-950 rounded-2xl p-4 border border-indigo-800">
          <p className="text-xs text-indigo-400 mb-1">AI trả lời:</p>
          <p className="text-base text-white leading-relaxed">{response}</p>
        </div>
      )}
    </div>
  );
}
