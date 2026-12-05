import { useEffect, useRef } from "react";

export function CursorGlow() {
  const cursorRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const cursor = cursorRef.current;
    if (!cursor) return;

    const coarsePointer = window.matchMedia("(pointer: coarse)");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let isListening = false;
    let animationFrame: number | null = null;
    let hasPosition = false;
    let targetX = 0;
    let targetY = 0;

    const renderPosition = () => {
      cursor.style.transform = `translate3d(${targetX}px, ${targetY}px, 0)`;
      animationFrame = null;
    };

    const onPointerMove = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;

      targetX = event.clientX;
      targetY = event.clientY;

      if (!hasPosition) {
        hasPosition = true;
        cursor.style.opacity = "1";
      }
      if (animationFrame === null) animationFrame = window.requestAnimationFrame(renderPosition);

      const target = event.target;
      const isInteractive =
        target instanceof Element &&
        Boolean(target.closest("a, button, [role='button'], input, textarea"));
      cursor.classList.toggle("is-interactive", isInteractive);
    };

    const hideCursor = () => {
      cursor.style.opacity = "0";
      cursor.classList.remove("is-interactive");
      if (animationFrame !== null) {
        window.cancelAnimationFrame(animationFrame);
        animationFrame = null;
      }
      hasPosition = false;
    };

    const updateListeners = () => {
      const shouldListen = !coarsePointer.matches && !reducedMotion.matches;
      if (shouldListen === isListening) return;

      isListening = shouldListen;
      if (shouldListen) {
        window.addEventListener("pointermove", onPointerMove, { passive: true });
        window.addEventListener("blur", hideCursor);
        document.addEventListener("pointerleave", hideCursor);
      } else {
        window.removeEventListener("pointermove", onPointerMove);
        window.removeEventListener("blur", hideCursor);
        document.removeEventListener("pointerleave", hideCursor);
        hideCursor();
      }
    };

    coarsePointer.addEventListener("change", updateListeners);
    reducedMotion.addEventListener("change", updateListeners);
    updateListeners();

    return () => {
      coarsePointer.removeEventListener("change", updateListeners);
      reducedMotion.removeEventListener("change", updateListeners);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("blur", hideCursor);
      document.removeEventListener("pointerleave", hideCursor);
      if (animationFrame !== null) window.cancelAnimationFrame(animationFrame);
    };
  }, []);

  return (
    <div ref={cursorRef} className="cursor-glow" aria-hidden="true">
      <span className="cursor-glow__halo" />
      <span className="cursor-glow__dot" />
    </div>
  );
}
