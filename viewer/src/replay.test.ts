import { readFileSync } from "node:fs";
import { describe, expect, test } from "vitest";
import {
  type Condition,
  type Experiment,
  type Metrics,
  type SimEvent,
  loadEvents,
  loadExperiment,
  loadJobs,
} from "./artifact";
import {
  type Replay,
  appliedCount,
  buildReplay,
  findMoments,
  firstDifference,
  partialStats,
  stateAt,
  stepCursor,
  waitReason,
} from "./replay";

const EXAMPLES = new URL("../public/examples/", import.meta.url);
const reader = (name: string) => async (path: string) =>
  readFileSync(new URL(`${name}/${path}`, EXAMPLES), "utf8");
const experiments = Object.fromEntries(
  await Promise.all(
    ["fragmentation", "handworked", "cluster", "fairness"].map(async (name) => [
      name,
      await loadExperiment(reader(name)),
    ]),
  ),
) as Record<string, Experiment>;

async function replay(name: string, ...condition: Condition): Promise<Replay> {
  const experiment = experiments[name]!;
  const workload = experiment.workloads[0]!;
  return buildReplay(
    await loadJobs(experiment, workload),
    experiment.nodes,
    await loadEvents(experiment, workload, condition),
  );
}

const at = (r: Replay, time: number, step = Infinity) => stateAt(r, appliedCount(r, { time, step }));
const ids = (tracks: { job: { id: number } }[]) => tracks.map((t) => t.job.id);
/** Job on each GPU, grouped by node; null is free. */
const layout = (r: Replay, time: number) => {
  const owners = at(r, time).owners.map((t) => t?.job.id ?? null);
  return r.nodes.map((gpus) => owners.splice(0, gpus));
};

describe("hand-worked examples", () => {
  // The tables of docs/SIMULATION.md.
  test.each([
    ["fifo", [0, 10, 15, 15, 19]],
    ["easy_backfill", [0, 10, 2, 15, 18]],
    ["sjf_estimate", [0, 12, 17, 17, 10]],
    ["sjf_skip", [0, 12, 2, 6, 10]],
    ["sjf_oracle", [0, 15, 2, 12, 10]],
    ["sjf_skip_oracle", [0, 12, 2, 6, 10]],
  ])("%s starts every job when the simulator does", async (policy, starts) => {
    const r = await replay("handworked", policy, "first_fit");
    expect(r.tracks.map((t) => t.start)).toEqual(starts);
  });

  test("under first fit, job 4 waits from 6 to 21 although 3 GPUs are free", async () => {
    const r = await replay("fragmentation", "fifo", "first_fit");
    expect(layout(r, 3)).toEqual([[0, 1, 1, 1], [2, 2, null, null]]);
    expect(layout(r, 6)).toEqual([[0, 3, 3, null], [2, 2, null, null]]);
    for (const time of [6, 13, 20]) {
      const state = at(r, time);
      expect(ids(state.waiting)).toEqual([4]);
      expect(state.freeTotal).toBeGreaterThanOrEqual(3);
      expect(waitReason(state.waiting[0]!, state)).toBe("fragmented");
    }
    expect(at(r, 21).waiting).toEqual([]);
    expect(layout(r, 21)).toEqual([[null, 3, 3, null], [4, 4, 4, null]]);
  });

  test("under best fit, job 4 starts as soon as it arrives", async () => {
    const r = await replay("fragmentation", "fifo", "best_fit");
    expect(r.byId.get(4)!.start).toBe(6);
    expect(layout(r, 6)).toEqual([[0, 4, 4, 4], [2, 2, 3, 3]]);
    expect(Math.max(...r.series.fragmented)).toBe(0);
  });
});

/** The obvious implementation: walk the log one event at a time. */
function* walk(r: Replay) {
  const owners = r.nodeOf.map((): number | null => null);
  const waiting: number[] = [];
  const running = new Set<number>();
  yield { owners: [...owners], waiting: [...waiting], running: [...running] };
  for (const event of r.events) {
    if (event.kind === "submitted") waiting.push(event.jobId!);
    if (event.kind === "started") {
      waiting.splice(waiting.indexOf(event.jobId!), 1);
      running.add(event.jobId!);
      for (const gpu of event.gpuIds) owners[gpu] = event.jobId;
    }
    if (event.kind === "completed") {
      running.delete(event.jobId!);
      for (const gpu of event.gpuIds) owners[gpu] = null;
    }
    yield { owners: [...owners], waiting: [...waiting], running: [...running] };
  }
}

const everyRun = Object.entries(experiments).flatMap(([name, experiment]) =>
  experiment.runs.map((run) => [name, run.policy, run.placement] as const),
);

describe.each(everyRun)("%s / %s / %s", (name, policy, placement) => {
  test("state after every event matches a walk through the log", async () => {
    const r = await replay(name, policy, placement);
    const expected = [...walk(r)];
    // Visited backward, so a state that depended on the direction of travel would show.
    for (let count = expected.length - 1; count >= 0; count--) {
      const state = stateAt(r, count);
      expect(state.owners.map((t) => t?.job.id ?? null)).toEqual(expected[count]!.owners);
      expect(ids(state.waiting)).toEqual(expected[count]!.waiting);
      expect(ids(state.running).sort()).toEqual(expected[count]!.running.sort());
    }
  });

  test("statistics at the end equal the metrics the evaluator recorded", async () => {
    const r = await replay(name, policy, placement);
    const recorded = experiments[name]!.runs.find(
      (run) => run.policy === policy && run.placement === placement,
    )!.metrics;
    const stats = partialStats(r, at(r, r.end), r.end);
    expect(stats.meanJct).toBeCloseTo(recorded.mean_jct!, 6);
    expect(stats.meanWait).toBeCloseTo(recorded.mean_wait!, 6);
    expect(stats.allocation).toBeCloseTo(recorded.gpu_allocation!, 9);
    expect(stats.throughput).toBeCloseTo(recorded.throughput_per_hour!, 9);
    expect(stats.fragmented).toBeCloseTo(recorded.fragmentation_share!, 9);
    // A side that ended earlier keeps its final values while the other one plays on.
    expect(partialStats(r, at(r, r.end + 999), r.end + 999)).toEqual(stats);
  });
});

describe("stepping", () => {
  test("simultaneous events are applied one at a time, then settle", async () => {
    const r = await replay("fragmentation", "fifo", "best_fit");
    // At t=6 job 4 arrives and starts.
    const before = at(r, 6, 0);
    expect(before.owners).toEqual(at(r, 5).owners);
    const middle = at(r, 6, 1);
    expect(ids(middle.waiting)).toEqual([4]);
    expect(middle.settled).toBe(false);
    expect(waitReason(middle.waiting[0]!, middle)).toBe("deciding");
    expect(ids(at(r, 6, 2).running)).toContain(4);
    expect(at(r, 6, 2).settled).toBe(true);
  });

  test("two runs step together, and stepping back retraces the steps", async () => {
    const pair = [
      await replay("fragmentation", "fifo", "first_fit"),
      await replay("fragmentation", "fifo", "best_fit"),
    ];
    let cursor = { time: 0, step: 0 };
    const visited = [];
    for (let i = 0; i < 100; i++) {
      visited.push(pair.map((r) => appliedCount(r, cursor)));
      const next = stepCursor(pair, cursor, 1);
      if (next.time === cursor.time && next.step === cursor.step) break;
      cursor = next;
    }
    expect(visited.at(-1)).toEqual(pair.map((r) => r.events.length));
    for (const counts of visited.reverse()) {
      expect(pair.map((r) => appliedCount(r, cursor))).toEqual(counts);
      cursor = stepCursor(pair, cursor, -1);
    }
    expect(cursor).toEqual({ time: 0, step: 0 });
  });

  test("stepping from between two events goes to the nearest one on each side", async () => {
    const r = await replay("fragmentation", "fifo", "first_fit");
    expect(stepCursor([r], { time: 12.7, step: Infinity }, 1).time).toBe(20);
    expect(stepCursor([r], { time: 12.7, step: Infinity }, -1).time).toBe(6);
  });
});

describe("moments", () => {
  test("the first difference and the start of fragmentation are found", async () => {
    const a = await replay("fragmentation", "fifo", "first_fit");
    const b = await replay("fragmentation", "fifo", "best_fit");
    expect(firstDifference(a, b)).toMatchObject({ time: 5, track: { job: { id: 3 } } });
    const moments = findMoments([a, b]);
    expect(moments.filter((m) => m.kind === "fragmentation")).toEqual([
      { time: 6, kind: "fragmentation", side: 0, label: "Fragmentation begins" },
    ]);
    expect(moments.find((m) => m.kind === "longest_wait" && m.side === 0)!.time).toBe(21);
  });

  test("a run does not differ from itself", async () => {
    const r = await replay("cluster", "fifo", "first_fit");
    expect(firstDifference(r, r)).toBeNull();
  });
});

test("every metric the viewer reads is one the evaluator writes", () => {
  // `satisfies` makes the type checker reject this list if it is not complete.
  const fields = {
    outcome: 1, jobs_unfinished: 1, jobs_not_submitted: 1, mean_jct: 1, mean_wait: 1, p99_wait: 1,
    max_wait: 1, p99_bounded_slowdown: 1, gpu_allocation: 1, throughput_per_hour: 1,
    fragmentation_share: 1, wait_by_gpus: 1,
  } satisfies Record<keyof Metrics, 1>;
  for (const experiment of Object.values(experiments))
    for (const { metrics } of experiment.runs)
      expect(Object.keys(metrics)).toEqual(expect.arrayContaining(Object.keys(fields)));
});

test("allocation so far counts running jobs only up to now", async () => {
  // By hand at t=6: job 0 has used 1 x 6 GPU-seconds, job 1 3 x 4, job 2 2 x 5 and job 3 2 x 1.
  const r = await replay("fragmentation", "fifo", "first_fit");
  expect(partialStats(r, at(r, 6), 6).allocation).toBe((6 + 12 + 10 + 2) / (8 * 6));
});

describe("jobs that may be split, on two nodes of 2 GPUs", () => {
  const job = (id: number, gpus: number) =>
    ({ id, submit: 0, gpus, runtime: 5, estimate: 5, colocated: false });
  const jobs = [job(0, 1), job(1, 1), job(2, 2)];
  const log = (second: number) =>
    [
      ...jobs.map(({ id }) => ({ time: 0, kind: "submitted", jobId: id, gpuIds: [] })),
      { time: 0, kind: "started", jobId: 0, gpuIds: [0] },
      { time: 0, kind: "started", jobId: 1, gpuIds: [second] },
      { time: 1, kind: "horizon", jobId: null, gpuIds: [] },
    ] as SimEvent[];

  test("are not called fragmented", () => {
    const r = buildReplay(jobs, [2, 2], log(2));
    const state = at(r, 0);
    expect(state.free).toEqual([1, 1]);
    expect(waitReason(state.waiting[0]!, state)).toBe("fits");
    expect(r.series.fragmented).toEqual([0, 0]);
  });

  test("cannot share a GPU", () => {
    expect(() => buildReplay(jobs, [2, 2], log(0))).toThrow("GPU 0 is already in use");
  });
});

test("a colocated job wider than a node is fragmented until enough whole nodes are free", () => {
  // Three nodes of 2 GPUs. Job 1 needs two whole nodes; jobs 0 and 2 each occupy part of one.
  const job = (id: number, gpus: number) =>
    ({ id, submit: 0, gpus, runtime: 5, estimate: 5, colocated: true });
  const log = [
    { time: 0, kind: "submitted", jobId: 0, gpuIds: [] },
    { time: 0, kind: "submitted", jobId: 1, gpuIds: [] },
    { time: 0, kind: "submitted", jobId: 2, gpuIds: [] },
    { time: 0, kind: "started", jobId: 0, gpuIds: [0] },
    { time: 0, kind: "started", jobId: 2, gpuIds: [2] },
    { time: 5, kind: "completed", jobId: 0, gpuIds: [0] },
    { time: 6, kind: "horizon", jobId: null, gpuIds: [] },
  ] as SimEvent[];
  const r = buildReplay([job(0, 1), job(1, 4), job(2, 1)], [2, 2, 2], log);
  const reasonAt = (time: number) => waitReason(r.byId.get(1)!, at(r, time));
  expect(r.byId.get(1)!.maxNodes).toBe(2);
  expect([reasonAt(0), reasonAt(5)]).toEqual(["fragmented", "fits"]);
  expect(r.series.fragmented).toEqual([1, 0, 0]);
});

describe("files that cannot be shown", () => {
  test.each([
    ["an older schema", '{"schema_version": 3}', "schema version 3. The viewer reads version 4"],
    ["no schema", "{}", "schema version (none)"],
    ["not JSON", "<html>", "results.json is not valid JSON"],
    ["no cluster", '{"schema_version": 4}', "does not describe a cluster"],
    ["no runs", '{"schema_version": 4, "cluster": {"nodes": [4]}, "runs": []}', "lists no runs"],
  ])("%s", async (_, text, message) => {
    await expect(loadExperiment(async () => text)).rejects.toThrow(message);
  });

  const job = { id: 0, submit: 0, gpus: 1, runtime: 5, estimate: 5, colocated: false };
  const event = (time: number, kind: SimEvent["kind"], jobId: number | null = 0, gpuIds = [0]) =>
    ({ time, kind, jobId, gpuIds: kind === "submitted" || jobId === null ? [] : gpuIds }) as SimEvent;
  const [submit, start, complete] = [event(0, "submitted"), event(0, "started"), event(5, "completed")];
  test.each([
    ["no outcome", [submit, start, complete], "no final outcome"],
    ["unknown job", [event(0, "submitted", 7)], "unknown job 7"],
    ["starts before it arrives", [start], "is not waiting"],
    ["a GPU that does not exist", [submit, event(0, "started", 0, [9])], "GPU 9 does not exist"],
    ["wrong number of GPUs", [submit, event(0, "started", 0, [0, 1])], "wrong number of GPUs"],
    ["time moving backward", [event(5, "submitted"), start], "time moves backward"],
    ["finishing twice", [submit, start, complete, complete], "is not running"],
    ["events after the end", [event(0, "drained", null), submit], "ends before its last event"],
  ])("a log with %s", (_, events, message) => {
    expect(() => buildReplay([job], [2], events)).toThrow(message);
  });

  test("a run cut by a horizon keeps its unfinished jobs", () => {
    const r = buildReplay([job], [2], [submit, start, event(3, "horizon", null)]);
    const state = at(r, 3);
    expect([r.outcome, ids(state.running)]).toEqual(["horizon", [0]]);
    expect(partialStats(r, state, 3)).toMatchObject({ meanJct: null, allocation: 0.5 });
  });
});
