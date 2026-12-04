import { clock } from "@/lib/format";

/** A metric as it was handed to the investigator. Gaps stay gaps. */
export function Sparkline({ points }: { points: [number, number | null][] }) {
  const values = points.map(([, value]) => value).filter((v): v is number => v !== null);
  const top = Math.max(1, ...values);
  const first = points[0][0];
  const span = Math.max(1, points[points.length - 1][0] - first);
  let path = "";
  let pen = false;
  for (const [offset, value] of points) {
    if (value === null) {
      pen = false;
      continue;
    }
    const x = ((offset - first) / span) * 300;
    const y = 58 - (value / top) * 54;
    path += `${pen ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
    pen = true;
  }
  return (
    <figure>
      <svg
        viewBox="0 0 300 60"
        preserveAspectRatio="none"
        className="h-16 w-full border-b border-rule"
        role="img"
        aria-label={`Values from ${clock(first)} to ${clock(first + span)}, peaking at ${top}`}
      >
        <path
          d={path}
          fill="none"
          stroke="var(--clock)"
          strokeWidth="1.5"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      <figcaption className="numeric flex justify-between text-[12.5px] text-dim">
        <span>{clock(first)}</span>
        <span>peak {top}</span>
        <span>{clock(first + span)}</span>
      </figcaption>
    </figure>
  );
}
