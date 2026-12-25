import type { ReactNode } from "react";
import { type Condition, type Experiment, runKey } from "./artifact";
import { clock, colorOf, duration, need, percent, plural, rate } from "./format";
import { type Replay, type State, type Track, partialStats } from "./replay";

const names = ["A", "B"] as const;

function Row({ label, values, note }: { label: string; values: ReactNode[]; note?: string }) {
  return (
    <tr title={note}>
      <th scope="row">{label}</th>
      {values.map((value, i) => (
        <td key={i} className="num">
          {value}
        </td>
      ))}
    </tr>
  );
}

const Head = ({ sides, extra }: { sides: number; extra?: string }) => (
  <thead>
    <tr>
      <td />
      {names.slice(0, sides).map((name) => (
        <th key={name} scope="col">
          <span className={`tag tag-${name}`}>{name}</span>
        </th>
      ))}
      {extra && <th scope="col">{extra}</th>}
    </tr>
  </thead>
);

/** "GPUs 4, 5 · node 1" */
function where(track: Track, replay: Replay) {
  const nodes = [...new Set(track.gpuIds.map((gpu) => replay.nodeOf[gpu]))];
  return (
    <>
      {track.gpuIds.length > 4
        ? `${track.gpuIds.slice(0, 3).join(" ")} … ${track.gpuIds.at(-1)}`
        : track.gpuIds.join(" ")}
      <small>node {nodes.join(", ")}</small>
    </>
  );
}

export function Inspector(props: {
  replays: Replay[];
  states: State[];
  counts: number[];
  time: number;
  end: number;
  exact: boolean;
  /** Whether a policy on screen is an oracle, which sees true runtimes. */
  oracle: boolean;
  selected: number | null;
  onJump: (time: number) => void;
}) {
  const { replays, counts, time, end, exact, oracle, selected, onJump } = props;
  const tracks = replays.map((r) => r.byId.get(selected ?? NaN));
  const job = tracks[0]?.job;
  if (!job)
    return (
      <section className="inspector">
        <h2>Job</h2>
        <p className="hint">Select a GPU or a waiting job to follow it in both runs.</p>
      </section>
    );
  const status = (track: Track, side: number) => {
    if (track.completedAt < counts[side]!) return "Finished";
    if (track.startedAt < counts[side]!) return "Running";
    return track.submittedAt < counts[side]! ? "Waiting" : "Not here yet";
  };
  const all = (f: (track: Track, side: number) => ReactNode) => tracks.map((t, i) => f(t!, i));
  const dash = <span className="none">–</span>;
  const arrived = tracks.some((t, i) => t!.submittedAt < counts[i]!);
  const jump = (at: number | null) =>
    at === null ? dash : <button onClick={() => onJump(at)}>{clock(at, end)}</button>;
  return (
    <section className="inspector">
      <h2>
        <span className="swatch" style={{ background: colorOf(tracks[0]!.order) }} />
        Job {job.id}
      </h2>
      <h3>
        {arrived ? "Known to the scheduler" : "Not known to the scheduler yet"}
        <small>at {clock(time, end)}</small>
      </h3>
      <dl>
        <dt>Arrives</dt>
        <dd className="num">{clock(job.submit, end)}</dd>
        <dt>Needs</dt>
        <dd>{need(tracks[0]!)}</dd>
        <dt>Estimated runtime</dt>
        <dd className="num">{duration(job.estimate)}</dd>
      </dl>
      <table>
        <Head sides={tracks.length} />
        <tbody>
          <Row label="State" values={all(status)} />
          <Row
            label="Waited so far"
            values={all((t, i) =>
              t.submittedAt < counts[i]!
                ? duration((t.startedAt < counts[i]! ? t.start! : Math.floor(time)) - job.submit)
                : dash,
            )}
          />
          <Row label="GPUs" values={all((t, i) => (t.startedAt < counts[i]! ? where(t, replays[i]!) : dash))} />
        </tbody>
      </table>
      <h3 className="hindsight">
        Hindsight{" "}
        <small>{oracle ? "the oracle sees the true runtime" : "recorded later, hidden from the scheduler"}</small>
      </h3>
      <table className="muted">
        <tbody>
          <Row
            label="True runtime"
            values={[duration(job.runtime), ...(exact ? ["= estimate"] : [])]}
            note={exact ? "In this workload every estimate equals the true runtime." : undefined}
          />
          <Row label="Starts" values={all((t) => jump(t.start))} />
          <Row label="Finishes" values={all((t) => jump(t.end))} />
          <Row label="Total wait" values={all((t) => (t.start === null ? dash : duration(t.start - job.submit)))} />
        </tbody>
      </table>
    </section>
  );
}

const change = (a: number | null, b: number | null) => {
  if (!a || b === null) return "–";
  const percent = Math.round(100 * (b / a - 1));
  return `${percent > 0 ? "+" : percent < 0 ? "−" : ""}${Math.abs(percent)}%`;
};

export function Results(props: {
  experiment: Experiment;
  workload: string;
  conditions: Condition[];
  replays: Replay[];
  states: State[];
  time: number;
  end: number;
}) {
  const { experiment, workload, conditions, replays, states, time, end } = props;
  const now = replays.map((r, i) => partialStats(r, states[i]!, Math.floor(time)));
  const sides = replays.length;
  const recorded = conditions.map(
    ([policy, placement]) =>
      experiment.runs.find((r) => r.workload === workload && r.policy === policy && r.placement === placement)!.metrics,
  );
  const cut = recorded.findIndex((m) => m.outcome !== "drained");
  const final = (label: string, f: (m: (typeof recorded)[number]) => number | null, show = duration, note?: string) => (
    <Row
      label={label}
      note={note}
      values={[
        ...recorded.map((m) => show(f(m))),
        ...(sides > 1 ? [show === duration && cut < 0 ? change(f(recorded[0]!), f(recorded[1]!)) : ""] : []),
      ]}
    />
  );
  const ratios = conditions.map((c) => experiment.waitRatios.get(runKey(workload, c)));
  const groups = recorded.map((m) => m.wait_by_gpus);
  return (
    <>
      <section>
        <h2>
          So far <small className="num">to {clock(time, end)}</small>
        </h2>
        <p className="hint">Partial until the run ends. Not results.</p>
        <table>
          <Head sides={sides} />
          <tbody>
            <Row label="Jobs arrived" values={now.map((s) => s.submitted)} />
            <Row label="Waiting, running" values={now.map((s) => `${s.waiting}, ${s.running}`)} />
            <Row label="Completed" values={now.map((s) => s.completed)} />
            <Row label="GPUs free" values={now.map((s) => s.available)} />
            <Row label="GPU allocation" values={now.map((s) => percent(s.allocation))} note="Share of GPU-seconds allocated so far. Not hardware utilization." />
            <Row label="Mean wait, started jobs" values={now.map((s) => duration(s.meanWait))} note="Leaves out the jobs that are still waiting, so it understates waiting." />
            <Row label="Mean JCT, finished jobs" values={now.map((s) => duration(s.meanJct))} note="Leaves out unfinished jobs, so it favors short ones." />
            <Row label="Jobs per hour" values={now.map((s) => rate(s.throughput))} />
            <Row label="Time fragmented" values={now.map((s) => percent(s.fragmented))} note="Share of the time so far in which a waiting job had enough free GPUs, but not on one node." />
          </tbody>
        </table>
      </section>
      <section>
        <h2>Whole run</h2>
        {cut < 0 ? (
          <p className="hint">
            {sides > 1 ? "Same workload, both finished." : "Every job finished."} From the evaluator.
          </p>
        ) : (
          <p className="warn">
            Not comparable: run {names[cut]} stopped with {plural(recorded[cut]!.jobs_unfinished, "unfinished job")}
            {recorded[cut]!.jobs_not_submitted > 0 && `, and ${recorded[cut]!.jobs_not_submitted} had not arrived`}.
          </p>
        )}
        <table>
          <Head sides={sides} extra={sides > 1 ? "B vs A" : undefined} />
          <tbody>
            {final("Mean JCT", (m) => m.mean_jct, duration, "Job completion time: completion minus arrival.")}
            {final("Mean wait", (m) => m.mean_wait)}
            {final("P99 wait", (m) => m.p99_wait, duration, "With 100 jobs or fewer this is the longest wait.")}
            {final("Longest wait", (m) => m.max_wait)}
            {final("P99 slowdown", (m) => m.p99_bounded_slowdown, rate, "Bounded slowdown: completion time over runtime, for runtimes of at least 10 s.")}
            {final("GPU allocation", (m) => m.gpu_allocation, percent)}
            {final("Jobs per hour", (m) => m.throughput_per_hour, rate)}
            {final("Time fragmented", (m) => m.fragmentation_share, percent)}
            {ratios.some((r) => r != null) && (
              <Row
                label="P99 vs EASY"
                note="P99 wait relative to EASY backfill on the same workload and placement."
                values={[
                  ...ratios.map((r) => (r == null ? "–" : `${(100 * r).toFixed(0)}%`)),
                  ...(sides > 1 ? [""] : []),
                ]}
              />
            )}
          </tbody>
        </table>
        {ratios.some((r) => r != null) && (
          <p className="hint">Provisional limit {experiment.limitPercent}%, not an established threshold.</p>
        )}
        {groups.every((g) => g && g.length > 1) && (
          <table className="groups">
            <thead>
              <tr>
                <th colSpan={sides + 2}>Mean wait by GPUs requested</th>
              </tr>
            </thead>
            <tbody>
              {groups[0]!.map((g, i) => (
                <Row
                  key={g.group}
                  label={`${plural(Number(g.group), "GPU")}, ${plural(g.jobs, "job")}`}
                  values={[
                    ...groups.map((side) => duration(side![i]!.mean_wait)),
                    ...(sides > 1 ? [change(g.mean_wait, groups[1]![i]!.mean_wait)] : []),
                  ]}
                />
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
