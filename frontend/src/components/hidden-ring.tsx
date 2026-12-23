/** Login picture: rows of ordinary payments, and the fraud ring that joins a few of them. */
const COLS = 15;
const ROWS = 11;
const STEP = 44;
const HUB = 81;
const at = (i: number) => [(i % COLS) * STEP + 22, Math.floor(i / COLS) * STEP + 22] as const;
// Which dots are joined, as positions in the grid.
const LINKS = [[49, 81], [81, 37], [81, 68], [81, 111], [81, 125], [68, 24], [68, 57], [111, 143], [125, 138], [49, 33], [49, 62]];
const RING = new Set(LINKS.flat());

export function HiddenRing({ className }: { className?: string }) {
  return (
    <svg viewBox={`0 0 ${COLS * STEP} ${ROWS * STEP}`} className={className} aria-hidden="true">
      {LINKS.map(([a, b]) => {
        const [x1, y1] = at(a);
        const [x2, y2] = at(b);
        return <line key={`${a}-${b}`} x1={x1} y1={y1} x2={x2} y2={y2} pathLength={1} className="ring-line" stroke="#2dd4bf" strokeWidth="2" />;
      })}
      {Array.from({ length: COLS * ROWS }, (_, i) => {
        const [cx, cy] = at(i);
        if (!RING.has(i)) return <circle key={i} cx={cx} cy={cy} r={4} fill="#33506b" />;
        return <circle key={i} cx={cx} cy={cy} r={i === HUB ? 13 : 8} fill={i === HUB ? "#a3e635" : "#2dd4bf"} className="ring-dot" />;
      })}
    </svg>
  );
}
