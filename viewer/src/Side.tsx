import { type CSSProperties, memo, useLayoutEffect, useRef, useState } from "react";
import type { Condition, Experiment, SimEvent } from "./artifact";
import { clock, colorOf, duration, inkOf, nameOf, need, plural } from "./format";
import { type Cursor, type Replay, type State, type Track, appliedCount, mostOn, overtaken, waitReason } from "./replay";

export interface Selection {
  selected: number | null;
  hovered: number | null;
  onSelect: (job: number | null) => void;
  onHover: (job: number | null) => void;
}

const jobStyle = (order: number) =>
  ({ "--job": colorOf(order), "--ink": inkOf(order) }) as CSSProperties;

export function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry!.contentRect;
      setSize({ width, height });
    });
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  return [ref, size] as const;
}

const GAP = 4;
const NODE_GAP = 12;
const NODE_PAD = 10;
const NODE_HEAD = 26;

/** The arrangement of nodes, and of GPUs in a node, that gives the largest GPUs. */
function arrange(nodes: number[], width: number, height: number) {
  const gpus = Math.max(...nodes);
  // The smallest legible size. If even that does not fit, the nodes fill the width and scroll.
  const columns = Math.min(gpus, 8);
  const node = Math.max(100, columns * (12 + GAP) - GAP + 2 * NODE_PAD + 2);
  let best = { size: 12, columns, across: Math.max(1, Math.floor((width + NODE_GAP) / (node + NODE_GAP))) };
  for (let across = 1; across <= nodes.length; across++) {
    const down = Math.ceil(nodes.length / across);
    for (let columns = 1; columns <= gpus; columns++) {
      if (gpus % columns && columns !== gpus) continue;
      const rows = Math.ceil(gpus / columns);
      const wide = (width - (across - 1) * NODE_GAP) / across - 2 * NODE_PAD - 2;
      const tall = (height - (down - 1) * NODE_GAP) / down - NODE_HEAD - NODE_PAD - 2;
      const size = Math.floor(
        Math.min((wide - (columns - 1) * GAP) / columns, (tall - (rows - 1) * GAP) / rows, 150),
      );
      if (size > best.size) best = { size, columns, across };
    }
  }
  return best;
}

/** Memoized, because a large cluster has hundreds of these and few change in one frame. */
const Gpu = memo(function Gpu(props: {
  id: number;
  track: Track | null;
  stranded: boolean;
  lit: boolean;
  pressed: boolean;
  /** Percent of the estimated runtime used. */
  used: number;
  size: number;
  onSelect: Selection["onSelect"];
  onHover: Selection["onHover"];
}) {
  const { id, track, stranded, lit, pressed, used, size, onSelect, onHover } = props;
  const index = size >= 52 && <small>{id}</small>;
  if (!track)
    return (
      <div className={stranded ? "gpu stranded" : "gpu"} title={`GPU ${id}, free`}>
        {index}
      </div>
    );
  const { job } = track;
  return (
    <button
      className={`gpu busy${lit ? " lit" : ""}`}
      style={jobStyle(track.order)}
      title={`GPU ${id}: job ${job.id}, ${need(track)}, estimated ${duration(job.estimate)}. The bar is time used of the estimate.`}
      aria-label={`GPU ${id}, running job ${job.id}`}
      aria-pressed={pressed}
      onClick={() => onSelect(pressed ? null : job.id)}
      onMouseEnter={() => onHover(job.id)}
      onMouseLeave={() => onHover(null)}
    >
      {index}
      <b key={job.id} style={{ fontSize: Math.max(11, Math.min(22, size * 0.34)) }}>
        {size >= 22 && job.id}
      </b>
      {size >= 22 && <i style={{ width: `${used}%` }} />}
    </button>
  );
});

function Cluster({ replay, state, time, pick }: { replay: Replay; state: State; time: number; pick: Selection }) {
  const { selected, hovered, onSelect, onHover } = pick;
  const [ref, { width, height }] = useSize<HTMLDivElement>();
  const { size, columns, across } = arrange(replay.nodes, width, height);
  const stranded = state.waiting.some((t) => waitReason(t, state) === "fragmented");
  let gpu = 0;
  return (
    <div className="cluster" ref={ref}>
      <div
        className="nodes"
        style={{ "--size": `${size}px`, gridTemplateColumns: `repeat(${across}, max-content)` } as CSSProperties}
      >
        {replay.nodes.map((gpus, node) => (
          <section className="node" key={node} aria-label={`Node ${node}`}>
            <header>
              <span>Node {node}</span>
              <span className={stranded && state.free[node] ? "num signal" : "num"}>
                {state.free[node]} free
              </span>
            </header>
            <div className="gpus" style={{ gridTemplateColumns: `repeat(${columns}, var(--size))` }}>
              {Array.from({ length: gpus }, () => {
                const id = gpu++;
                const track = state.owners[id] ?? null;
                return (
                  <Gpu
                    key={id}
                    id={id}
                    track={track}
                    stranded={stranded}
                    lit={!!track && (selected === track.job.id || hovered === track.job.id)}
                    pressed={!!track && selected === track.job.id}
                    used={track ? Math.min(100, Math.floor((100 * (time - track.start!)) / track.job.estimate)) : 0}
                    size={size}
                    onSelect={onSelect}
                    onHover={onHover}
                  />
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

function reasonText(track: Track, state: State): string {
  switch (waitReason(track, state)) {
    case "too_few":
      return `Too few free (${state.freeTotal})`;
    case "fragmented":
      return `${state.freeTotal} free, at most ${mostOn(track.maxNodes, state.free)} on ${track.maxNodes === 1 ? "one node" : `${track.maxNodes} nodes`}`;
    case "fits":
      return "Fits now, held by the policy";
    case "deciding":
      return "Being decided";
  }
}

// shortcut: at most 60 queued jobs are listed, virtualize the list if longer queues matter.
const LISTED = 60;

function Queue({ state, time, rows, pick }: { state: State; time: number; rows: number; pick: Selection }) {
  const { waiting } = state;
  return (
    <div className="queue" style={{ "--rows": rows } as CSSProperties}>
      <table>
        <thead>
          <tr>
            <th>
              Waiting <span className="num">{waiting.length}</span>
            </th>
            <th>Needs</th>
            <th className="right">Estimate</th>
            <th className="right">Waited</th>
            <th>Why it is not running</th>
          </tr>
        </thead>
        <tbody>
          {waiting.slice(0, LISTED).map((track) => {
            const { job } = track;
            const reason = waitReason(track, state);
            return (
              <tr
                key={job.id}
                className={`${pick.selected === job.id ? "selected" : ""} ${reason}`}
                onClick={() => pick.onSelect(pick.selected === job.id ? null : job.id)}
                onMouseEnter={() => pick.onHover(job.id)}
                onMouseLeave={() => pick.onHover(null)}
              >
                <td>
                  <button className="job" style={jobStyle(track.order)} aria-pressed={pick.selected === job.id}>
                    <span className="swatch" />
                    Job <span className="num">{job.id}</span>
                  </button>
                </td>
                <td className="num" title={need(track)}>
                  {job.gpus} GPU{job.gpus > 1 && "s"}
                </td>
                <td className="num right">{duration(job.estimate)}</td>
                <td className="num right">{duration(Math.floor(time) - job.submit)}</td>
                <td className="reason">{reasonText(track, state)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {!waiting.length && <p className="empty">No jobs are waiting.</p>}
      {waiting.length > LISTED && <p className="empty">And {waiting.length - LISTED} more.</p>}
    </div>
  );
}

function describe(event: SimEvent, replay: Replay): string {
  const track = replay.byId.get(event.jobId ?? NaN);
  switch (event.kind) {
    case "submitted":
      return `Job ${event.jobId} arrived, needs ${need(track!)}`;
    case "started": {
      const passed = overtaken(replay, track!);
      return `Job ${event.jobId} started${passed ? `, ahead of ${plural(passed, "earlier job")}` : ""}`;
    }
    case "completed":
      return `Job ${event.jobId} finished`;
    case "drained":
      return "All jobs finished";
    case "horizon":
      return "Stopped at the time limit";
    case "stalled":
      return "Stopped: the policy starts no more jobs";
  }
}

function Latest({ replay, cursor }: { replay: Replay; cursor: Cursor }) {
  const count = appliedCount(replay, cursor);
  if (!count) return <p className="latest">Before the first event</p>;
  const { time } = replay.events[count - 1]!;
  let from = count - 1;
  while (replay.events[from - 1]?.time === time) from--;
  const events = replay.events.slice(from, count);
  return (
    <p className="latest" title={events.map((e) => describe(e, replay)).join("\n")}>
      <span className="num">{clock(time, replay.end)}</span>
      {events.slice(-3).map((e) => describe(e, replay)).join(" · ")}
    </p>
  );
}

export function Side(props: {
  name: string;
  experiment: Experiment;
  condition: Condition;
  replay: Replay;
  state: State;
  cursor: Cursor;
  /** Rows of the queue to make room for. Fixed for a run, so that nothing moves during playback. */
  rows: number;
  pick: Selection;
  onChange: (condition: Condition) => void;
}) {
  const { name, experiment, condition, replay, state, cursor, rows, pick, onChange } = props;
  const [policy, placement] = condition;
  const policies = [...new Set(experiment.runs.map((r) => r.policy))];
  const placements = [...new Set(experiment.runs.map((r) => r.placement))];
  const oracle = experiment.runs.find((r) => r.policy === policy)!.oracle;
  const total = replay.nodeOf.length;
  const time = Math.min(cursor.time, replay.end);
  return (
    <section className={`side side-${name}`} aria-label={`Run ${name}`}>
      <header className="config">
        <span className="tag">{name}</span>
        <select aria-label={`Policy of run ${name}`} value={policy} onChange={(e) => onChange([e.target.value, placement])}>
          {policies.map((p) => (
            <option key={p} value={p}>
              {nameOf(p)}
            </option>
          ))}
        </select>
        <select
          aria-label={`Placement of run ${name}`}
          value={placement}
          disabled={placements.length < 2}
          title={placements.length < 2 ? "This example was recorded with one placement rule." : undefined}
          onChange={(e) => onChange([policy, e.target.value])}
        >
          {placements.map((p) => (
            <option key={p} value={p}>
              {nameOf(p)}
            </option>
          ))}
        </select>
        {oracle && (
          <span className="oracle" title="Uses true runtimes, which no real scheduler has.">
            Oracle
          </span>
        )}
        <span className="allocated">
          <b className="num">
            {total - state.freeTotal}
            <small>/{total}</small>
          </b>{" "}
          GPUs allocated
        </span>
      </header>
      <Latest replay={replay} cursor={cursor} />
      <Cluster replay={replay} state={state} time={time} pick={pick} />
      <Queue state={state} time={time} rows={rows} pick={pick} />
    </section>
  );
}
