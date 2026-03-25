/**
 * Audio utilities for the Voice AI frontend.
 *
 * `encodeWAV`  – converts a Float32Array of PCM samples into a WAV ArrayBuffer.
 * `resampleTo` – linear-interpolation resampler (good enough for voice).
 * `float32ToInt16` – quantise floating-point PCM to 16-bit signed integers.
 */

/** Write a little-endian 16-bit integer into a DataView. */
function writeInt16(view: DataView, offset: number, value: number) {
  view.setInt16(offset, value, /*littleEndian=*/ true);
}

/** Write a little-endian 32-bit integer into a DataView. */
function writeInt32(view: DataView, offset: number, value: number) {
  view.setInt32(offset, value, /*littleEndian=*/ true);
}

/** Write an ASCII string into a DataView at byte offset. */
function writeString(view: DataView, offset: number, str: string) {
  for (let i = 0; i < str.length; i++) {
    view.setUint8(offset + i, str.charCodeAt(i));
  }
}

/**
 * Convert a Float32Array of normalised PCM samples [-1, 1] to 16-bit signed
 * integers and pack them into a WAV ArrayBuffer ready for upload.
 *
 * @param samples  Float32 PCM samples (mono).
 * @param sampleRate  Samples per second (e.g. 16000).
 */
export function encodeWAV(samples: Float32Array, sampleRate: number): ArrayBuffer {
  const numChannels = 1;
  const bitsPerSample = 16;
  const bytesPerSample = bitsPerSample / 8;
  const blockAlign = numChannels * bytesPerSample;
  const byteRate = sampleRate * blockAlign;
  const dataSize = samples.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);

  // RIFF chunk descriptor
  writeString(view, 0, "RIFF");
  writeInt32(view, 4, 36 + dataSize); // ChunkSize
  writeString(view, 8, "WAVE");

  // "fmt " sub-chunk
  writeString(view, 12, "fmt ");
  writeInt32(view, 16, 16); // Subchunk1Size for PCM
  writeInt16(view, 20, 1); // AudioFormat = PCM
  writeInt16(view, 22, numChannels);
  writeInt32(view, 24, sampleRate);
  writeInt32(view, 28, byteRate);
  writeInt16(view, 32, blockAlign);
  writeInt16(view, 34, bitsPerSample);

  // "data" sub-chunk
  writeString(view, 36, "data");
  writeInt32(view, 40, dataSize);

  // PCM samples
  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    writeInt16(view, offset, s < 0 ? s * 32768 : s * 32767);
  }

  return buffer;
}

/**
 * Simple linear-interpolation resampler.
 * Handles upsampling and downsampling.
 */
export function resampleTo(
  samples: Float32Array,
  inputRate: number,
  outputRate: number
): Float32Array {
  if (inputRate === outputRate) return samples;

  const ratio = inputRate / outputRate;
  const outputLength = Math.floor(samples.length / ratio);
  const output = new Float32Array(outputLength);

  for (let i = 0; i < outputLength; i++) {
    const srcIndex = i * ratio;
    const srcFloor = Math.floor(srcIndex);
    const srcCeil = Math.min(srcFloor + 1, samples.length - 1);
    const frac = srcIndex - srcFloor;
    output[i] = samples[srcFloor] * (1 - frac) + samples[srcCeil] * frac;
  }

  return output;
}

/**
 * Encode raw Float32 PCM to a base64 WAV string (16 kHz mono 16-bit).
 * This is what the backend Groq Whisper expects.
 */
export function pcmToBase64Wav(
  float32: Float32Array,
  inputSampleRate: number
): string {
  const resampled = resampleTo(float32, inputSampleRate, 16_000);
  const wavBuffer = encodeWAV(resampled, 16_000);
  const bytes = new Uint8Array(wavBuffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}
