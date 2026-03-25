import { useEffect, useRef } from "react";

/** Calls `callback` on every animation frame via requestAnimationFrame. */
export function useAnimationFrame(callback: () => void) {
  const cbRef = useRef(callback);
  cbRef.current = callback;

  useEffect(() => {
    let rafId: number;
    const loop = () => {
      cbRef.current();
      rafId = requestAnimationFrame(loop);
    };
    rafId = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(rafId);
  }, []);
}
