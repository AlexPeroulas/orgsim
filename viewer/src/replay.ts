/**
 * Rebuilds what happened from a recorded event log.
 *
 * There is no scheduling logic here. The state at any moment is a function of the events up to
 * it, so moving backward and forward cannot give different answers.
 */

import { ArtifactError, type Job, type SimEvent } from "./artifact";

export interface Track {
  job: Job;
  /** The most nodes the job may use: for a colocated one, the fewest that could hold it. */
  maxNodes: number;
  /** Position in the workload. It picks the color, so a job looks the same in every run. */
  order: number;
  /** Positions in the event log; Infinity if it never happened. */
  submittedAt: number;
  startedAt: number;
  completedAt: number;
  start: number | null;
  end: number | null;
  gpuIds: number[];
}

/** One value for each distinct time, holding until the next one. */
export interface Series {
  allocated: number[];
  waiting: number[];
  completed: number[];
  /** Waiting colocated jobs with enough free GPUs in total, but spread over too many nodes. */
  fragmented: number[];
}

export interface Replay {
  nodes: number[];
  nodeOf: number[];
  events: SimEvent[];
  tracks: Track[];
  byId: Map<number, Track>;
  /** Distinct event times, and the number of events up to and including each. */
  times: number[];
  counts: number[];
  series: Series;
  /** Seconds with any fragmented job, up to each distinct time. */
  fragmentedUntil: number[];
  first: number;
  end: number;
  outcome: SimEvent["kind"];
}

export interface State {
  /** The job on each GPU. */
  owners: (Track | null)[];
  waiting: Track[];
  running: Track[];
  completed: Track[];
  free: number[];
  freeTotal: number;
  /** False between two events of the same second, when the scheduler has not finished deciding. */
  settled: boolean;
}

/** A moment. `step` counts events within the second, so simultaneous events can be stepped through. */
export interface Cursor {
  time: number;
  step: number;
}

const upperBound = (values: number[], value: number) => {
  let low = 0;
  let high = values.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (values[middle]! <= value) low = middle + 1;
    else high = middle;
  }
  return low;
};

/** The most GPUs that `count` nodes can offer together. */
export const mostOn = (count: number, free: number[]) =>
  [...free].sort((a, b) => b - a).slice(0, count).reduce((sum, n) => sum + n, 0);

export function buildReplay(jobs: Job[], nodes: number[], events: SimEvent[]): Replay {
  const nodeOf = nodes.flatMap((gpus, node) => Array<number>(gpus).fill(node));
  const tracks = jobs.map(
    (job, order): Track => ({
      job,
      maxNodes: job.colocated ? 1 + nodes.findIndex((_, i) => mostOn(i + 1, nodes) >= job.gpus) : nodes.length,
      order,
      submittedAt: Infinity,
      startedAt: Infinity,
      completedAt: Infinity,
      start: null,
      end: null,
      gpuIds: [],
    }),
  );
  const byId = new Map(tracks.map((track) => [track.job.id, track]));
  const busy = new Set<number>();
  const free = [...nodes];
  // GPUs needed -> waiting colocated jobs, and the most nodes each may use
  const demand = new Map<number, { count: number; maxNodes: number }>();
  const times: number[] = [];
  const counts: number[] = [];
  const series: Series = { allocated: [], waiting: [], completed: [], fragmented: [] };
  const fragmentedUntil: number[] = [];
  let waiting = 0;
  let completed = 0;

  const fail = (index: number, problem: string): never => {
    throw new ArtifactError(`Event ${index + 1} at t=${events[index]?.time}: ${problem}.`);
  };

  events.forEach((event, i) => {
    if (i && event.time < events[i - 1]!.time) fail(i, "time moves backward");
    if (event.kind === "submitted" || event.kind === "started" || event.kind === "completed") {
      const track = byId.get(event.jobId ?? NaN) ?? fail(i, `unknown job ${event.jobId}`);
      const { gpus, colocated, id } = track.job;
      const queue = (change: number) => {
        if (!colocated) return;
        const count = (demand.get(gpus)?.count ?? 0) + change;
        demand.set(gpus, { count, maxNodes: track.maxNodes });
      };
      if (event.kind === "submitted") {
        if (track.submittedAt !== Infinity) fail(i, `job ${id} arrives twice`);
        track.submittedAt = i;
        waiting++;
        queue(1);
      } else if (event.kind === "started") {
        if (track.submittedAt === Infinity || track.startedAt !== Infinity)
          fail(i, `job ${id} starts but is not waiting`);
        if (event.gpuIds.length !== gpus) fail(i, `job ${id} has the wrong number of GPUs`);
        for (const gpu of event.gpuIds) {
          if (nodeOf[gpu] === undefined) fail(i, `GPU ${gpu} does not exist`);
          if (busy.has(gpu)) fail(i, `GPU ${gpu} is already in use`);
          busy.add(gpu);
          free[nodeOf[gpu]!]!--;
        }
        track.startedAt = i;
        track.start = event.time;
        track.gpuIds = event.gpuIds;
        waiting--;
        queue(-1);
      } else {
        if (track.startedAt === Infinity || track.completedAt !== Infinity)
          fail(i, `job ${id} finishes but is not running`);
        for (const gpu of track.gpuIds) {
          busy.delete(gpu);
          free[nodeOf[gpu]!]!++;
        }
        track.completedAt = i;
        track.end = event.time;
        completed++;
      }
    } else if (i !== events.length - 1) fail(i, "the run ends before its last event");

    if (events[i + 1]?.time === event.time) return;
    const previous = times.length - 1;
    fragmentedUntil.push(
      previous < 0
        ? 0
        : fragmentedUntil[previous]! +
            (series.fragmented[previous] ? event.time - times[previous]! : 0),
    );
    const total = nodeOf.length - busy.size;
    let split = 0;
    for (const [gpus, { count, maxNodes }] of demand)
      if (count && gpus <= total && mostOn(maxNodes, free) < gpus) split += count;
    times.push(event.time);
    counts.push(i + 1);
    series.allocated.push(busy.size);
    series.waiting.push(waiting);
    series.completed.push(completed);
    series.fragmented.push(split);
  });

  const last = events.at(-1);
  if (!last || last.jobId !== null) throw new ArtifactError("The event log has no final outcome.");
  return {
    nodes,
    nodeOf,
    events,
    tracks,
    byId,
    times,
    counts,
    series,
    fragmentedUntil,
    first: times[0]!,
    end: last.time,
    outcome: last.kind,
  };
}

/** Index of the last distinct time at or before `time`, or -1. */
export const indexAt = (replay: Replay, time: number) => upperBound(replay.times, time) - 1;

/** How many events happen exactly at `time`. */
function eventsAt(replay: Replay, time: number): number {
  const i = indexAt(replay, time);
  return i >= 0 && replay.times[i] === time ? replay.counts[i]! - (replay.counts[i - 1] ?? 0) : 0;
}

/** How many events have been applied at a cursor. */
export function appliedCount(replay: Replay, { time, step }: Cursor): number {
  const i = indexAt(replay, time);
  if (i < 0) return 0;
  return replay.counts[i]! - Math.max(0, eventsAt(replay, time) - step);
}

export function stateAt(replay: Replay, count: number): State {
  const owners = replay.nodeOf.map((): Track | null => null);
  const free = [...replay.nodes];
  const waiting: Track[] = [];
  const running: Track[] = [];
  const completed: Track[] = [];
  for (const track of replay.tracks) {
    if (track.completedAt < count) completed.push(track);
    else if (track.startedAt < count) {
      running.push(track);
      for (const gpu of track.gpuIds) {
        owners[gpu] = track;
        free[replay.nodeOf[gpu]!]!--;
      }
    } else if (track.submittedAt < count) waiting.push(track);
  }
  waiting.sort((a, b) => a.submittedAt - b.submittedAt);
  return {
    owners,
    waiting,
    running,
    completed,
    free,
    freeTotal: free.reduce((sum, n) => sum + n, 0),
    settled: replay.events[count]?.time !== replay.events[count - 1]?.time,
  };
}

export type WaitReason = "too_few" | "fragmented" | "fits" | "deciding";

/** Why a waiting job is not running, from the free GPUs alone. It says nothing about the policy. */
export function waitReason({ job, maxNodes }: Track, state: State): WaitReason {
  if (!state.settled) return "deciding";
  if (job.gpus > state.freeTotal) return "too_few";
  if (job.gpus > mostOn(maxNodes, state.free)) return "fragmented";
  return "fits";
}

/** Statistics of the run up to a moment. They are partial until the run has drained. */
export interface Partial {
  submitted: number;
  completed: number;
  running: number;
  waiting: number;
  allocated: number;
  available: number;
  allocation: number | null;
  meanWait: number | null; // of the jobs that have started
  meanJct: number | null; // of the jobs that have completed
  throughput: number | null;
  fragmented: number | null;
}

const mean = (values: number[]) =>
  values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;

export function partialStats(replay: Replay, state: State, time: number): Partial {
  const now = Math.min(time, replay.end);
  const span = now - replay.first;
  const started = [...state.running, ...state.completed];
  const gpuSeconds = started.reduce(
    (sum, t) => sum + t.job.gpus * (Math.min(t.end ?? now, now) - t.start!),
    0,
  );
  const i = indexAt(replay, now);
  const fragmented =
    (replay.fragmentedUntil[i] ?? 0) + (replay.series.fragmented[i] ? now - replay.times[i]! : 0);
  return {
    submitted: started.length + state.waiting.length,
    completed: state.completed.length,
    running: state.running.length,
    waiting: state.waiting.length,
    allocated: replay.nodeOf.length - state.freeTotal,
    available: state.freeTotal,
    allocation: span > 0 ? gpuSeconds / (span * replay.nodeOf.length) : null,
    meanWait: mean(started.map((t) => t.start! - t.job.submit)),
    meanJct: mean(state.completed.map((t) => t.end! - t.job.submit)),
    throughput: span > 0 ? (3600 * state.completed.length) / span : null,
    fragmented: span > 0 ? fragmented / span : null,
  };
}

/** Moves one event forward or back. Runs side by side share the cursor. */
export function stepCursor(replays: Replay[], cursor: Cursor, direction: 1 | -1): Cursor {
  const time = Math.floor(cursor.time);
  const total = Math.max(...replays.map((r) => eventsAt(r, time)));
  const step = Math.min(cursor.step, total);
  const at = (t: number, s: number): Cursor => ({
    time: t,
    step: s >= Math.max(...replays.map((r) => eventsAt(r, t))) ? Infinity : s,
  });
  if (direction === 1) {
    if (step < total) return at(time, step + 1);
    const next = Math.min(...replays.map((r) => r.times[indexAt(r, time) + 1] ?? Infinity));
    return next === Infinity ? { time, step: Infinity } : at(next, 1);
  }
  if (step > 1) return at(time, step - 1);
  const before = Math.max(
    ...replays.map((r) => {
      const i = indexAt(r, time);
      return r.times[r.times[i] === time ? i - 1 : i] ?? -Infinity;
    }),
  );
  return before === -Infinity ? { time, step: 0 } : { time: before, step: Infinity };
}

export interface Moment {
  time: number;
  kind: "difference" | "fragmentation" | "longest_wait" | "queue_peak" | "end";
  side: number | null;
  label: string;
}

/** The earliest moment at which a job is started differently in two runs of one workload. */
export function firstDifference(a: Replay, b: Replay): { time: number; track: Track } | null {
  let found: { time: number; track: Track } | null = null;
  for (const track of a.tracks) {
    const other = b.byId.get(track.job.id)!;
    if (track.start === other.start && String(track.gpuIds) === String(other.gpuIds)) continue;
    const time = Math.min(track.start ?? Infinity, other.start ?? Infinity);
    if (!found || time < found.time) found = { time, track };
  }
  return found;
}

export function findMoments(replays: Replay[]): Moment[] {
  const moments: Moment[] = [];
  const [a, b] = replays;
  if (a && b) {
    const difference = firstDifference(a, b);
    if (difference)
      moments.push({
        time: difference.time,
        kind: "difference",
        side: null,
        label: `First difference: job ${difference.track.job.id}`,
      });
  }
  replays.forEach((replay, side) => {
    const { fragmented, waiting } = replay.series;
    fragmented.forEach((count, i) => {
      if (count && !fragmented[i - 1])
        moments.push({
          time: replay.times[i]!,
          kind: "fragmentation",
          side,
          label: "Fragmentation begins",
        });
    });
    const waited = (t: Track) => (t.start === null ? -1 : t.start - t.job.submit);
    const longest = replay.tracks.reduce<Track | null>(
      (best, t) => (waited(t) > (best ? waited(best) : 0) ? t : best),
      null,
    );
    if (longest)
      moments.push({
        time: longest.start!,
        kind: "longest_wait",
        side,
        label: `Longest wait ends: job ${longest.job.id}`,
      });
    const peak = Math.max(...waiting);
    if (peak > 0)
      moments.push({
        time: replay.times[waiting.indexOf(peak)]!,
        kind: "queue_peak",
        side,
        label: `Longest queue: ${peak} waiting`,
      });
    moments.push({ time: replay.end, kind: "end", side, label: "Run ends" });
  });
  return moments.sort((x, y) => x.time - y.time);
}

/** How many jobs that arrived earlier were still waiting when this one started. */
export function overtaken(replay: Replay, track: Track): number {
  return replay.tracks.filter(
    (t) => t.submittedAt < track.submittedAt && t.startedAt > track.startedAt,
  ).length;
}
