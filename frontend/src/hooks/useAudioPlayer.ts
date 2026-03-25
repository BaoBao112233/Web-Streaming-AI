/**
 * useAudioPlayer
 * --------------
 * Collects base64-encoded MP3 chunks from the WebSocket and plays them
 * sequentially via the Web Audio API once `flush()` is called.
 *
 * Usage:
 *   const { enqueue, flush, isPlaying, analyserNode } = useAudioPlayer();
 *   // On each "audio" WebSocket frame:
 *   enqueue(base64mp3Chunk);
 *   // On "tts_done":
 *   flush();
 */

import { useCallback, useRef, useState } from "react";

export function useAudioPlayer() {
  const ctxRef = useRef<AudioContext | null>(null);
  const chunksRef = useRef<string[]>([]);
  const [isPlaying, setIsPlaying] = useState(false);
  const analyserRef = useRef<AnalyserNode | null>(null);

  /** Lazily initialise the AudioContext (must be triggered by user gesture). */
  const getCtx = useCallback((): AudioContext => {
    if (!ctxRef.current) {
      ctxRef.current = new AudioContext({ sampleRate: 44100 });
      const analyser = ctxRef.current.createAnalyser();
      analyser.fftSize = 256;
      analyser.connect(ctxRef.current.destination);
      analyserRef.current = analyser;
    }
    return ctxRef.current;
  }, []);

  /** Enqueue a base64-encoded MP3 chunk received from the server. */
  const enqueue = useCallback((base64mp3: string) => {
    chunksRef.current.push(base64mp3);
  }, []);

  /**
   * Decode & play all queued chunks in order, then clear the queue.
   * Safe to call even if no chunks are queued.
   */
  const flush = useCallback(async () => {
    const chunks = chunksRef.current.splice(0);
    if (chunks.length === 0) return;

    const ctx = getCtx();

    // Concatenate base64 chunks → Uint8Array
    const binaryStr = chunks.map((c) => atob(c)).join("");
    const bytes = new Uint8Array(binaryStr.length);
    for (let i = 0; i < binaryStr.length; i++) {
      bytes[i] = binaryStr.charCodeAt(i);
    }

    try {
      if (ctx.state === "suspended") await ctx.resume();
      const audioBuffer = await ctx.decodeAudioData(bytes.buffer.slice(0));
      const source = ctx.createBufferSource();
      source.buffer = audioBuffer;

      if (analyserRef.current) {
        source.connect(analyserRef.current);
      } else {
        source.connect(ctx.destination);
      }

      setIsPlaying(true);
      source.onended = () => setIsPlaying(false);
      source.start();
    } catch (err) {
      console.error("[AudioPlayer] Decode error:", err);
      setIsPlaying(false);
    }
  }, [getCtx]);

  /** Stop playback and clear queue. */
  const stop = useCallback(() => {
    chunksRef.current = [];
    ctxRef.current?.close();
    ctxRef.current = null;
    analyserRef.current = null;
    setIsPlaying(false);
  }, []);

  return { enqueue, flush, stop, isPlaying, analyserNode: analyserRef };
}
