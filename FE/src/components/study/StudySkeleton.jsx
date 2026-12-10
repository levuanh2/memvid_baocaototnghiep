/**
 * Reusable loading skeleton blocks for StudyShell pages.
 * Reuses DocumentSkeleton's visual pattern (`bg-surface-elevated animate-pulse`
 * inside `surface-card` tokens) so dark/light mode and `prefers-reduced-motion`
 * apply consistently without introducing fake metrics or extra dependencies.
 */

export function SkeletonBar({ width = "100%", height = 14, radius = 6, className = "", style }) {
  return (
    <span
      className={`block bg-surface-elevated animate-pulse ${className}`}
      style={{ width, maxWidth: "100%", height, borderRadius: radius, ...style }}
    />
  );
}

export function SkeletonCircle({ size = 40, className = "" }) {
  return (
    <span
      className={`block shrink-0 rounded-full bg-surface-elevated animate-pulse ${className}`}
      style={{ width: size, height: size }}
    />
  );
}

export function SkeletonCardList({
  count = 3,
  lines = [58, 80, 45],
  stepFirstLine = 12,
  gap = "gap-2.5",
  cardClassName = "!py-5",
}) {
  return (
    <div className={`flex flex-col ${gap}`} aria-hidden="true">
      {Array.from({ length: count }, (_, idx) => (
        <div key={idx} className={`surface-card ${cardClassName} flex flex-col gap-3`}>
          {lines.map((line, lineIdx) => {
            const w = typeof line === "number"
              ? `${lineIdx === 0 && stepFirstLine ? Math.min(92, line + idx * stepFirstLine) : line}%`
              : line;
            return <SkeletonBar key={lineIdx} width={w} height={lineIdx === 0 ? 14 : 11} />;
          })}
        </div>
      ))}
    </div>
  );
}

export function SkeletonStatRow({ count = 4 }) {
  return (
    <div className="stat-row" aria-hidden="true">
      {Array.from({ length: count }, (_, idx) => (
        // Each bar sits in a line box of the label/value type (statRow.css; zero-width space), so the
        // skeleton is exactly as tall as the row it stands for and nothing below moves (CLS).
        <div key={idx} className="stat-row__item">
          <span className="block" style={{ fontSize: 13 }}><SkeletonBar width="72%" height={13} className="!inline-block align-middle" />{"\u200b"}</span>
          <span className="block" style={{ fontSize: 24, lineHeight: 1.2 }}><SkeletonBar width="48%" height={22} className="!inline-block align-middle" />{"\u200b"}</span>
        </div>
      ))}
    </div>
  );
}
