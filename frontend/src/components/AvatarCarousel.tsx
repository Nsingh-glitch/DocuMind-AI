import React, { useCallback, useEffect, useRef, useState } from "react";

export interface PresetAvatar {
  id: string;
  label: string;
  emoji: string;
  bg: string;
  activeBg: string;
}

export const DEFAULT_AVATARS: PresetAvatar[] = [
  { id: "fox", label: "Fox", emoji: "🦊", bg: "bg-zinc-800/90", activeBg: "bg-orange-500" },
  { id: "panda", label: "Panda", emoji: "🐼", bg: "bg-zinc-800/90", activeBg: "bg-slate-600" },
  { id: "frog", label: "Frog", emoji: "🐸", bg: "bg-zinc-800/90", activeBg: "bg-emerald-500" },
  { id: "lion", label: "Lion", emoji: "🦁", bg: "bg-zinc-800/90", activeBg: "bg-amber-500" },
  { id: "tiger", label: "Tiger", emoji: "🐯", bg: "bg-zinc-800/90", activeBg: "bg-orange-600" },
  { id: "bear", label: "Bear", emoji: "🐻", bg: "bg-zinc-800/90", activeBg: "bg-stone-600" },
  { id: "koala", label: "Koala", emoji: "🐨", bg: "bg-zinc-800/90", activeBg: "bg-sky-500" },
];

const N = DEFAULT_AVATARS.length;
const SLOT_WIDTH = 64;
const VISIBLE_OFFSETS = [-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5];

function wrapIndex(index: number): number {
  return ((index % N) + N) % N;
}

export function getAvatarById(id?: string | null): PresetAvatar | undefined {
  return DEFAULT_AVATARS.find((a) => a.id === id);
}

export function UserAvatar({
  avatarId,
  name,
  size = "sm",
  className = "",
}: {
  avatarId?: string | null;
  name?: string | null;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const avatar = getAvatarById(avatarId);
  const dims =
    size === "lg" ? "h-14 w-14 text-3xl" : size === "md" ? "h-10 w-10 text-xl" : "h-8 w-8 text-base";
  if (avatar) {
    return (
      <span
        className={`inline-flex shrink-0 items-center justify-center rounded-full ${avatar.activeBg} ${dims} select-none${className ? ` ${className}` : ""}`}
        aria-label={avatar.label}
      >
        {avatar.emoji}
      </span>
    );
  }
  const initials = (name || "U")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-full bg-lime-400/20 font-semibold text-lime-300 ${dims} text-xs${className ? ` ${className}` : ""}`}
    >
      {initials}
    </span>
  );
}

interface AvatarCarouselProps {
  value: string;
  onChange: (avatarId: string) => void;
  compact?: boolean;
  enableGlobalArrowKeys?: boolean;
}

export const AvatarCarousel: React.FC<AvatarCarouselProps> = ({
  value,
  onChange,
  compact = false,
  enableGlobalArrowKeys = true,
}) => {
  const initialIdx = Math.max(
    0,
    DEFAULT_AVATARS.findIndex((a) => a.id === value)
  );
  const [virtualIndex, setVirtualIndex] = useState<number>(initialIdx);
  const [dragOffset, setDragOffset] = useState<number>(0);
  const [isDragging, setIsDragging] = useState<boolean>(false);

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const virtualIndexRef = useRef<number>(virtualIndex);
  virtualIndexRef.current = virtualIndex;
  const wheelLockRef = useRef<number>(0);
  const dragRef = useRef({ down: false, startX: 0, moved: false, offset: 0 });

  const selected = DEFAULT_AVATARS[wrapIndex(virtualIndex)] ?? DEFAULT_AVATARS[2];

  useEffect(() => {
    const targetIdx = DEFAULT_AVATARS.findIndex((a) => a.id === value);
    if (targetIdx === -1) return;
    setVirtualIndex((curr) => {
      const currMod = wrapIndex(curr);
      if (currMod === targetIdx) return curr;
      let diff = targetIdx - currMod;
      if (diff > N / 2) diff -= N;
      if (diff < -N / 2) diff += N;
      return curr + diff;
    });
  }, [value]);

  const selectSlot = useCallback(
    (nextVirtual: number) => {
      virtualIndexRef.current = nextVirtual;
      setVirtualIndex(nextVirtual);
      const nextAvatar = DEFAULT_AVATARS[wrapIndex(nextVirtual)];
      if (nextAvatar) onChange(nextAvatar.id);
    },
    [onChange]
  );

  const stepBy = useCallback(
    (delta: number) => {
      if (delta === 0) return;
      selectSlot(virtualIndexRef.current + delta);
    },
    [selectSlot]
  );

  useEffect(() => {
    const el = viewportRef.current;
    if (!el) return;
    const handleWheel = (e: WheelEvent) => {
      e.preventDefault();
      const raw = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
      if (raw === 0) return;
      const now = Date.now();
      if (now - wheelLockRef.current < 130) return;
      wheelLockRef.current = now;
      stepBy(raw > 0 ? 1 : -1);
    };
    el.addEventListener("wheel", handleWheel, { passive: false });
    return () => el.removeEventListener("wheel", handleWheel);
  }, [stepBy]);

  useEffect(() => {
    if (!enableGlobalArrowKeys) return;
    const handleWindowKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const active = document.activeElement as HTMLElement | null;
      const tag = active?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || active?.isContentEditable) {
        return;
      }
      e.preventDefault();
      stepBy(e.key === "ArrowRight" ? 1 : -1);
    };
    window.addEventListener("keydown", handleWindowKeyDown);
    return () => window.removeEventListener("keydown", handleWindowKeyDown);
  }, [enableGlobalArrowKeys, stepBy]);

  useEffect(() => {
    const handleMove = (e: PointerEvent) => {
      if (!dragRef.current.down) return;
      const dx = e.clientX - dragRef.current.startX;
      if (Math.abs(dx) > 6) {
        dragRef.current.moved = true;
        setIsDragging(true);
      }
      if (dragRef.current.moved) {
        dragRef.current.offset = dx;
        setDragOffset(dx);
      }
    };

    const handleUp = () => {
      if (!dragRef.current.down) return;
      dragRef.current.down = false;
      const dx = dragRef.current.offset;
      const wasMoved = dragRef.current.moved;
      dragRef.current.offset = 0;
      setDragOffset(0);
      setIsDragging(false);

      if (wasMoved) {
        const delta = Math.round(-dx / SLOT_WIDTH);
        if (delta !== 0) stepBy(delta);
        window.setTimeout(() => {
          dragRef.current.moved = false;
        }, 60);
      }
    };

    window.addEventListener("pointermove", handleMove);
    window.addEventListener("pointerup", handleUp);
    window.addEventListener("pointercancel", handleUp);
    return () => {
      window.removeEventListener("pointermove", handleMove);
      window.removeEventListener("pointerup", handleUp);
      window.removeEventListener("pointercancel", handleUp);
    };
  }, [stepBy]);

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    dragRef.current = { down: true, startX: e.clientX, moved: false, offset: 0 };
  };

  const onViewportKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      e.stopPropagation();
      stepBy(1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      e.stopPropagation();
      stepBy(-1);
    }
  };

  return (
    <div className={`flex flex-col items-center w-full select-none ${compact ? "my-1" : "mt-5 mb-4"}`}>
      {!compact && (
        <>
          <div
            className={`flex h-16 w-16 items-center justify-center rounded-full ${selected.activeBg} ring-2 ring-white/90 shadow-lg text-3xl transition-all duration-300`}
          >
            {selected.emoji}
          </div>
          <p className="mt-2.5 text-sm font-semibold text-current">Choose your avatar</p>
          <p className="text-xs opacity-65">Scroll, swipe, use arrow keys, or tap</p>
        </>
      )}

      <div
        ref={viewportRef}
        tabIndex={0}
        role="listbox"
        aria-label="Choose an avatar"
        onPointerDown={onPointerDown}
        onKeyDown={onViewportKeyDown}
        className="relative mt-3 h-20 w-full overflow-hidden touch-pan-y cursor-grab active:cursor-grabbing focus:outline-none"
      >
        {VISIBLE_OFFSETS.map((offset) => {
          const slot = virtualIndex + offset;
          const avatar = DEFAULT_AVATARS[wrapIndex(slot)];
          const isSelected = offset === 0;
          const x = offset * SLOT_WIDTH + dragOffset;

          return (
            <div
              key={slot}
              style={{
                width: SLOT_WIDTH,
                transform: `translate(calc(-50% + ${x}px), -50%)`,
              }}
              className={`absolute left-1/2 top-1/2 flex items-center justify-center ${
                isDragging ? "" : "transition-transform duration-300 ease-out"
              }`}
            >
              <button
                type="button"
                role="option"
                aria-selected={isSelected}
                title={avatar.label}
                onClick={() => {
                  if (dragRef.current.moved) return;
                  selectSlot(slot);
                }}
                className={`flex items-center justify-center rounded-full transition-all duration-300 ease-out focus:outline-none ${
                  isSelected
                    ? `h-14 w-14 text-2xl ${avatar.activeBg} ring-2 ring-white scale-110 shadow-lg opacity-100`
                    : `h-11 w-11 text-xl ${avatar.bg} hover:bg-zinc-700 scale-95 opacity-60 hover:opacity-95`
                }`}
              >
                {avatar.emoji}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
