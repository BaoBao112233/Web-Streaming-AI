"use client";

/**
 * AudioVisualizer
 * ---------------
 * Canvas-based frequency bar visualizer.
 *
 * Props:
 *   analyserNode – a React ref to an AnalyserNode (mic or TTS playback).
 *   active       – when false the bars animate to zero.
 *   color        – bar fill colour (CSS string).
 */

import { useAnimationFrame } from "@/hooks/useAnimationFrame";
import { MutableRefObject, useRef } from "react";

interface Props {
  analyserNode: MutableRefObject<AnalyserNode | null>;
  active: boolean;
  color?: string;
}

export function AudioVisualizer({
  analyserNode,
  active,
  color = "#6366f1",
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useAnimationFrame(() => {
    const canvas = canvasRef.current;
    const analyser = analyserNode.current;
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    if (!analyser || !active) {
      // Draw flat line when idle
      ctx.strokeStyle = color + "55";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(0, H / 2);
      ctx.lineTo(W, H / 2);
      ctx.stroke();
      return;
    }

    const bufferLength = analyser.frequencyBinCount;
    const dataArray = new Uint8Array(bufferLength);
    analyser.getByteFrequencyData(dataArray);

    const barWidth = (W / bufferLength) * 2.5;
    let x = 0;

    for (let i = 0; i < bufferLength; i++) {
      const barHeight = (dataArray[i] / 255) * H;
      ctx.fillStyle = color;
      ctx.fillRect(x, H - barHeight, barWidth, barHeight);
      x += barWidth + 1;
    }
  });

  return (
    <canvas
      ref={canvasRef}
      width={400}
      height={80}
      className="w-full rounded-xl opacity-90"
      style={{ background: "transparent" }}
    />
  );
}
