import { useId, useState } from "react";
import { clock, gb, stamp } from "./data";

type Values = (number | null)[];
type Props = {
  values: Values;
  comparison?: Values;
  down?: Values;
  start?: number;
  highlight?: [number, number];
  label: string;
  onSelect?: (n: number) => void;
};

export function Chart({
  values,
  comparison,
  down,
  start = 0,
  highlight,
  label,
  onSelect,
}: Props) {
  const id = useId();
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(
    1,
    ...[...values, ...(comparison || [])].map((x) => x ?? 0),
  );
  const peakDown = Math.max(1, ...(down ?? []).map((n) => n ?? 0));
  const w = 960,
    h = 154;
  const x = (n: number) => (n * w) / (values.length - 1);
  const y = (v: number) => h - 6 - (v / max) * (h - 12);
  function path(items: Values, fill = false) {
    let d = "",
      first = 0;
    items.forEach((v, i) => {
      if (v === null) return;
      const move = items[i - 1] == null;
      if (move) first = i;
      d += (move ? "M" : "L") + x(i) + "," + y(v);
      if (fill && items[i + 1] == null)
        d += " L" + x(i) + "," + h + " L" + x(first) + "," + h + " Z";
    });
    return d;
  }
  const at = (n: number) => (comparison ? clock(start + n) : stamp(start + n));
  const read = (n: number | null) => (n == null ? "No sample" : gb(n) + " GB");
  function pointer(e: React.MouseEvent<SVGSVGElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    const position = (e.clientX - r.left) / Math.max(1, r.width);
    return Math.max(
      0,
      Math.min(values.length - 1, Math.round(position * (values.length - 1))),
    );
  }
  return (
    <div className="plot">
      <div className="axis">
        <span>{gb(max)}</span>
        <span>{gb(max / 2)}</span>
        <span>0 GB</span>
      </div>
      <svg
        role="img"
        aria-label={label}
        viewBox={"0 0 " + w + " " + h}
        preserveAspectRatio="none"
        onPointerMove={(e) => setHover(pointer(e))}
        onPointerLeave={() => setHover(null)}
        onClick={(e) => onSelect?.(pointer(e) + start)}
        tabIndex={onSelect ? 0 : undefined}
        onFocus={() => {
          if (onSelect) setHover(0);
        }}
        onBlur={() => setHover(null)}
        onKeyDown={(e) => {
          if (!onSelect) return;
          const current = hover ?? 0;
          if (e.key === "Enter") onSelect(current + start);
          else if (e.key === "ArrowLeft") setHover(Math.max(0, current - 1));
          else if (e.key === "ArrowRight")
            setHover(Math.min(values.length - 1, current + 1));
          else if (e.key === "Home") setHover(0);
          else if (e.key === "End") setHover(values.length - 1);
          else return;
          e.preventDefault();
        }}
      >
        <defs>
          <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
            <stop stopColor="currentColor" stopOpacity=".26" />
            <stop offset="1" stopColor="currentColor" stopOpacity=".01" />
          </linearGradient>
        </defs>
        {[6, h / 2, h - 6].map((i) => (
          <line
            key={i}
            x1="0"
            y1={i}
            x2={w}
            y2={i}
            stroke="#2b394b"
            strokeDasharray="4 5"
          />
        ))}
        {highlight && (
          <rect
            x={x(highlight[0] - start)}
            width={x(highlight[1] - highlight[0])}
            height={h}
            fill="#c09bff"
            opacity=".13"
          />
        )}
        <path d={path(values, true)} fill={"url(#" + id + ")"} />
        {comparison && (
          <path
            d={path(comparison)}
            stroke="#aab9d2"
            fill="none"
            strokeDasharray="5 4"
            strokeWidth="2"
            vectorEffect="non-scaling-stroke"
          />
        )}
        <path
          d={path(values)}
          stroke="currentColor"
          fill="none"
          strokeWidth="2"
          vectorEffect="non-scaling-stroke"
        />
        {hover !== null && (
          <line
            x1={x(hover)}
            x2={x(hover)}
            y1={0}
            y2={h}
            stroke="white"
            opacity=".7"
          />
        )}
      </svg>
      {down && (
        <svg
          className="outage-bars"
          viewBox={"0 0 " + down.length + " 24"}
          preserveAspectRatio="none"
          role="img"
          aria-label="Down sectors per interval"
          onPointerMove={(e) => setHover(pointer(e))}
          onPointerLeave={() => setHover(null)}
          onClick={(e) => onSelect?.(pointer(e) + start)}
        >
          {down.map((count, i) =>
            count ? (
              <rect
                key={i}
                x={i}
                width={1}
                y={24 - (count / peakDown) * 24}
                height={(count / peakDown) * 24}
                fill="currentColor"
              />
            ) : null,
          )}
        </svg>
      )}
      {hover !== null && (
        <div className={"tooltip " + (hover > values.length / 2 ? "left" : "")}>
          {at(hover)} UTC · {read(values[hover])}
          {down && down[hover] !== null && " / " + down[hover] + " down"}
          {comparison && " / prior " + read(comparison[hover])}
        </div>
      )}
      <div className="ticks">
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i}>
            {at(
              Math.min(values.length - 1, Math.round((i * values.length) / 4)),
            )}
          </span>
        ))}
      </div>
    </div>
  );
}
