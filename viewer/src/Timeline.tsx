import { type PointerEvent, memo, useMemo, useState, useSyncExternalStore } from "react";
import { clock, colorOf } from "./format";
import { type Cursor, type Replay, indexAt } from "./replay";
import { useSize } from "./Side";

const STEPS = [1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1200, 1800, 3600, 7200, 14400, 21600, 43200, 86400, 172800, 604800];

const runsOf = (gpus: number[]) => {
  const runs: [from: number, length: number][] = [];
  for (const gpu of gpus) {
    const last = runs.at(-1);
    if (last && gpu === last[0] + last[1]) last[1]++;
    else runs.push([gpu, 1]);
  }
  return runs;
};

/** Every job as a bar on the GPUs it held. */
const Occupancy = memo(function Occupancy(props: {
  replay: Replay;
  x: (time: number) => number;
  width: number;
  height: number;
  lit: number | null;
}) {
  const { replay, x, width, height, lit } = props;
  const gap = Math.min(2, height / 4 / replay.nodes.length);
  const row = (height - gap * (replay.nodes.length - 1)) / replay.nodeOf.length;
  const y = (gpu: number) => gpu * row + gap * replay.nodeOf[gpu]!;
  const seam = row >= 5 ? 1 : 0;
  return (
    <svg width={width} height={height + 5} aria-hidden>
      {replay.nodes.map((gpus, node) => {
        const first = replay.nodeOf.indexOf(node);
        return <rect key={node} className="track-bed" y={y(first)} width={x(replay.end)} height={gpus * row} />;
      })}
      {replay.tracks.map((track) => {
        if (track.start === null) return null;
        const from = x(track.start);
        const wide = Math.max(1, x(track.end ?? replay.end) - from - 1);
        return runsOf(track.gpuIds).map(([gpu, length]) => (
          <rect
            key={`${track.job.id}-${gpu}`}
            x={from}
            y={y(gpu)}
            width={wide}
            height={Math.max(0.75, length * row - seam)}
            fill={colorOf(track.order)}
            opacity={lit === null || lit === track.job.id ? 1 : 0.28}
          />
        ));
      })}
      {replay.series.fragmented.map((count, i) =>
        count ? (
          <rect
            key={i}
            className="split"
            x={x(replay.times[i]!)}
            y={height + 2}
            width={Math.max(1, x(replay.times[i + 1] ?? replay.end) - x(replay.times[i]!))}
            height={3}
          />
        ) : null,
      )}
    </svg>
  );
});

function stepPath(replay: Replay, values: number[], x: (t: number) => number, y: (v: number) => number) {
  let path = "";
  values.forEach((value, i) => {
    path += i ? `H${x(replay.times[i]!).toFixed(1)}V${y(value).toFixed(1)}` : `M${x(replay.times[0]!)} ${y(value)}`;
  });
  return path;
}

/** One quantity over time, one line for each run, on one scale. */
const Lines = memo(function Lines(props: {
  replays: Replay[];
  values: number[][];
  max: number;
  x: (time: number) => number;
  width: number;
  height: number;
}) {
  const { replays, values, max, x, width, height } = props;
  const y = (value: number) => height - 3 - (value / max) * (height - 8);
  return (
    <svg width={width} height={height} aria-hidden>
      <line className="base" x2={width} y1={y(0) + 0.5} y2={y(0) + 0.5} />
      <line className="grid" x2={width} y1={y(max) + 0.5} y2={y(max) + 0.5} />
      {replays.map((replay, side) => (
        <path key={side} className={`line line-${"AB"[side]}`} d={stepPath(replay, values[side]!, x, y)} />
      ))}
    </svg>
  );
});

const SHORT = matchMedia("(max-height: 820px)");
const useShortWindow = () =>
  useSyncExternalStore(
    (changed) => {
      SHORT.addEventListener("change", changed);
      return () => SHORT.removeEventListener("change", changed);
    },
    () => SHORT.matches,
  );

export function Timeline(props: {
  replays: Replay[];
  labels: string[];
  cursor: Cursor;
  lit: number | null;
  onSeek: (time: number) => void;
}) {
  const { replays, labels, cursor, lit, onSeek } = props;
  const [ref, { width }] = useSize<HTMLDivElement>();
  const [hover, setHover] = useState<number | null>(null);
  const first = Math.min(...replays.map((r) => r.first));
  const end = Math.max(...replays.map((r) => r.end));
  const span = Math.max(1, end - first);
  const x = useMemo(() => (time: number) => ((time - first) / span) * width, [first, span, width]);
  const gpus = replays[0]!.nodeOf.length;
  const short = useShortWindow();
  const height = short ? 34 : Math.min(52, Math.max(40, gpus * 3));
  const chartHeight = short ? 22 : 30;

  const charts = useMemo(() => {
    const chart = (label: string, values: number[][], max?: number) => ({
      label,
      values,
      max: max ?? Math.max(1, ...values.map((v) => v.reduce((a, b) => Math.max(a, b), 0))),
    });
    return [
      chart("GPUs allocated", replays.map((r) => r.series.allocated), gpus),
      chart("Jobs waiting", replays.map((r) => r.series.waiting)),
      chart("Jobs completed", replays.map((r) => r.series.completed), replays[0]!.tracks.length),
      chart("Fragmented jobs", replays.map((r) => r.series.fragmented)),
    ];
  }, [replays, gpus]);

  const step = STEPS.find((s) => (s / span) * width >= 76) ?? STEPS.at(-1)!;
  const ticks = [];
  for (let t = Math.ceil(first / step) * step; t <= end; t += step) if (x(t) < width - 58) ticks.push(t);

  const timeAt = (event: PointerEvent) => {
    const box = event.currentTarget.getBoundingClientRect();
    const share = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    return Math.round(first + share * span);
  };
  const valueAt = (values: number[], replay: Replay, time: number) => values[indexAt(replay, time)] ?? 0;
  const shown = hover ?? Math.floor(cursor.time);

  return (
    <div className="timeline">
      <div className="gutter" aria-hidden>
        {replays.map((_, side) => (
          <div key={side} style={{ height: height + 5 }} className="run-label">
            <span className={`tag tag-${"AB"[side]}`}>{"AB"[side]}</span>
            <span>{labels[side]}</span>
          </div>
        ))}
        {charts.map(({ label, values, max }) => (
          <div key={label} style={{ height: chartHeight }} className="chart-label">
            <span className={label === "Fragmented jobs" ? "split-label" : undefined}>{label}</span>
            {replays.map((replay, side) => (
              <b key={side} className={`num value-${"AB"[side]}`}>
                {valueAt(values[side]!, replay, shown)}
              </b>
            ))}
            <small className="num">{max}</small>
          </div>
        ))}
      </div>
      <div
        className="plots"
        ref={ref}
        role="slider"
        tabIndex={0}
        aria-label="Simulated time"
        aria-valuemin={first}
        aria-valuemax={end}
        aria-valuenow={Math.floor(cursor.time)}
        aria-valuetext={clock(cursor.time, end)}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          onSeek(timeAt(e));
        }}
        onPointerMove={(e) => {
          setHover(timeAt(e));
          if (e.currentTarget.hasPointerCapture(e.pointerId)) onSeek(timeAt(e));
        }}
        onPointerLeave={() => setHover(null)}
      >
        {width > 0 && (
          <>
            {replays.map((replay, side) => (
              <Occupancy key={side} {...{ replay, x, width, height, lit }} />
            ))}
            {charts.map(({ label, values, max }) => (
              <Lines key={label} {...{ replays, values, max, x, width }} height={chartHeight} />
            ))}
            <div className="axis num">
              {ticks.map((t) => (
                <span key={t} style={{ left: x(t) }}>
                  {clock(t, end)}
                </span>
              ))}
            </div>
            {hover !== null && (
              <div className={`ghost num${x(hover) > width - 90 ? " left" : ""}`} style={{ left: x(hover) }}>
                <span>{clock(hover, end)}</span>
              </div>
            )}
            <div className="playhead" style={{ left: x(Math.min(end, Math.max(first, cursor.time))) }} />
          </>
        )}
      </div>
    </div>
  );
}
