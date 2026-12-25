import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  type Condition,
  type Experiment,
  type ReadFile,
  fromFolder,
  fromUrl,
  loadEvents,
  loadExperiment,
  loadJobs,
} from "./artifact";
import { clock, duration, labelOf } from "./format";
import { Inspector, Results } from "./Rail";
import {
  type Cursor,
  type Replay,
  appliedCount,
  buildReplay,
  findMoments,
  stateAt,
  stepCursor,
} from "./replay";
import { Side } from "./Side";
import { Timeline } from "./Timeline";

interface Example {
  id: string;
  title: string;
  label: "illustration" | "single_run";
  summary: string;
  caveat: string;
  view: { a: Condition; b: Condition; time: number; job: number | null };
}

/** Everything on screen that belongs to one loaded pair of runs. It is replaced as a whole. */
interface Session {
  about: Pick<Example, "id" | "title" | "label" | "summary" | "caveat">;
  experiment: Experiment;
  workload: string;
  /** Always two runs of `workload`, so a comparison across workloads cannot be made. */
  conditions: [Condition, Condition];
  replays: [Replay, Replay];
}

const SPEEDS = [0.25, 0.5, 1, 2, 4, 8];
const RATES = [1, 2, 5, 10, 30, 60, 120, 300, 600, 1200, 1800, 3600, 7200, 14400];
/** Simulated seconds per real second at 1×, so that any run plays in about 40 seconds. */
const baseRate = (span: number) => RATES.find((r) => span / r <= 45) ?? span / 45;

async function loadPair(experiment: Experiment, workload: string, conditions: [Condition, Condition]) {
  const jobs = await loadJobs(experiment, workload);
  const replay = async (c: Condition) =>
    buildReplay(jobs, experiment.nodes, await loadEvents(experiment, workload, c));
  return [await replay(conditions[0]), await replay(conditions[1])] as [Replay, Replay];
}

const Icon = ({ d }: { d: string }) => (
  <svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor" aria-hidden>
    <path d={d} />
  </svg>
);
const ICONS = {
  restart: "M3 3h1.8v10H3zM13 3v10L5.8 8z",
  back: "M10.8 3v10L4 8zM11.6 3h1.6v10h-1.6z",
  play: "M4.5 2.5v11l9-5.5z",
  pause: "M4 3h3v10H4zM9 3h3v10H9z",
  forward: "M5.2 3v10L12 8zM2.8 3h1.6v10H2.8z",
};

export function App() {
  const [examples, setExamples] = useState<Example[]>([]);
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [compare, setCompare] = useState(true);
  const [cursor, setCursor] = useState<Cursor>({ time: 0, step: Infinity });
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);
  const request = useRef(0);
  const folder = useRef<HTMLInputElement>(null);

  /** Loads something, and drops the result if the user has asked for something else since. */
  const load = useCallback(async (work: () => Promise<() => void>) => {
    const id = ++request.current;
    try {
      const apply = await work();
      if (id !== request.current) return;
      setError(null);
      apply();
    } catch (problem) {
      if (id === request.current) setError(problem instanceof Error ? problem.message : String(problem));
    }
  }, []);

  const openExample = useCallback(
    (example: Example) =>
      load(async () => {
        const experiment = await loadExperiment(fromUrl(`./examples/${example.id}`));
        const workload = experiment.workloads[0]!;
        const { a, b, time, job } = example.view;
        const conditions: [Condition, Condition] = [a, b];
        const replays = await loadPair(experiment, workload, conditions);
        return () => {
          setSession({ about: example, experiment, workload, conditions, replays });
          setPlaying(false);
          setCursor({ time, step: Infinity });
          setSelected(job);
        };
      }),
    [load],
  );

  const openFolder = (read: ReadFile, name: string) =>
    load(async () => {
      const experiment = await loadExperiment(read);
      const [first, second] = experiment.runs;
      const workload = first!.workload;
      const a: Condition = [first!.policy, first!.placement];
      const b: Condition = second?.workload === workload ? [second.policy, second.placement] : a;
      const replays = await loadPair(experiment, workload, [a, b]);
      return () => {
        setSession({
          about: {
            id: "folder",
            title: name,
            label: "single_run",
            summary: "Loaded from this computer. The files are read in the browser and are not sent anywhere.",
            caveat: "One recorded workload at a time. Use the paired comparison of orgsim compare for conclusions.",
          },
          experiment,
          workload,
          conditions: [a, b],
          replays,
        });
        setPlaying(false);
        setCursor({ time: replays[0].first, step: Infinity });
        setSelected(null);
      };
    });

  const change = (workload: string, conditions: [Condition, Condition]) =>
    session &&
    load(async () => {
      const replays = await loadPair(session.experiment, workload, conditions);
      return () => {
        setSession({ ...session, workload, conditions, replays });
        if (workload !== session.workload) {
          setCursor({ time: replays[0].first, step: Infinity });
          setSelected(null);
        }
      };
    });

  useEffect(() => {
    void load(async () => {
      const { examples } = JSON.parse(await fromUrl("./examples")("index.json")) as { examples: Example[] };
      return () => {
        setExamples(examples);
        void openExample(examples[0]!);
      };
    });
  }, [load, openExample]);

  const replays = useMemo(
    () => (session ? (compare ? session.replays : [session.replays[0]]) : []),
    [session, compare],
  );
  const moments = useMemo(() => findMoments(replays), [replays]);
  const first = Math.min(...replays.map((r) => r.first));
  const end = Math.max(...replays.map((r) => r.end));
  const rate = baseRate(end - first) * speed;

  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let previous = performance.now();
    const tick = (now: number) => {
      // A tab in the background pauses the animation; do not jump when it comes back.
      const elapsed = Math.min(0.1, (now - previous) / 1000);
      previous = now;
      setCursor(({ time }) => ({ time: Math.min(end, time + elapsed * rate), step: Infinity }));
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, rate, end]);

  useEffect(() => {
    if (playing && cursor.time >= end) setPlaying(false);
  }, [playing, cursor.time, end]);

  const seek = useCallback((time: number) => {
    setPlaying(false);
    setCursor({ time, step: Infinity });
  }, []);
  const step = (direction: 1 | -1) => {
    setPlaying(false);
    setCursor((current) => stepCursor(replays, current, direction));
  };
  const toggle = () => {
    if (playing) setCursor(({ time }) => ({ time: Math.floor(time), step: Infinity }));
    else if (cursor.time >= end) setCursor({ time: first, step: Infinity });
    setPlaying(!playing);
  };
  const restart = () => {
    setPlaying(false);
    setCursor({ time: first, step: 0 });
  };
  const splits = moments.filter((m) => m.kind === "fragmentation");
  const now = Math.floor(cursor.time);
  const nextSplit = splits.find((m) => m.time > now) ?? splits[0];
  const keyMoments = moments.filter((m) => m.kind !== "fragmentation");

  const keys = useRef<(event: KeyboardEvent) => void>(() => {});
  keys.current = (event) => {
    if (!session || event.ctrlKey || event.metaKey || event.altKey) return;
    const target = event.target as HTMLElement;
    if (target.closest("select, input") || (event.key === " " && target.closest("button"))) return;
    const action: Record<string, () => void> = {
      " ": toggle,
      ArrowRight: () => step(1),
      ArrowLeft: () => step(-1),
      Home: restart,
      End: () => seek(end),
      f: () => nextSplit && seek(nextSplit.time),
      Escape: () => setSelected(null),
    };
    if (!action[event.key]) return;
    event.preventDefault();
    action[event.key]!();
  };
  useEffect(() => {
    const listen = (event: KeyboardEvent) => keys.current(event);
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);

  const counts = replays.map((r) => appliedCount(r, cursor));
  const states = replays.map((r, i) => stateAt(r, counts[i]!));
  const rows = Math.min(4, Math.max(2, ...replays.flatMap((r) => r.series.waiting)));
  const pick = { selected, hovered, onSelect: setSelected, onHover: setHovered };

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <img src="./mark.svg" alt="" width="20" height="20" />
          <b>Inference Inc.</b>
          <span>Cluster replay</span>
        </div>
        <nav aria-label="Examples">
          {examples.map((example) => (
            <button
              key={example.id}
              aria-current={session?.about.id === example.id ? "page" : undefined}
              onClick={() => void openExample(example)}
            >
              {example.title}
            </button>
          ))}
          {session?.about.id === "folder" && <button aria-current="page">{session.about.title}</button>}
        </nav>
        <button className="ghosted" onClick={() => folder.current?.click()} title="A folder written by orgsim compare --out">
          Open a saved run
        </button>
        <input
          ref={(element) => {
            folder.current = element;
            element?.setAttribute("webkitdirectory", "");
          }}
          type="file"
          hidden
          onChange={(event) => {
            const { files } = event.target;
            if (files?.length) void openFolder(fromFolder(files), files[0]!.webkitRelativePath.split("/")[0]!);
            event.target.value = "";
          }}
        />
      </header>

      {error && (
        <div className="error" role="alert">
          <b>This run cannot be shown.</b> {error}
          {session && <button onClick={() => setError(null)}>Dismiss</button>}
        </div>
      )}

      {session && (
        <>
          <main>
            <div className="intro">
              <h1>
                {session.about.title}
                <span className="label">{session.about.label === "illustration" ? "Illustration" : "Single run"}</span>
                <small>{session.about.caveat}</small>
              </h1>
              {session.experiment.workloads.length > 1 && (
                <select
                  aria-label="Workload"
                  value={session.workload}
                  onChange={(e) => void change(e.target.value, session.conditions)}
                >
                  {session.experiment.workloads.map((name) => (
                    <option key={name}>{name}</option>
                  ))}
                </select>
              )}
              <div className="segmented" role="group" aria-label="Runs shown">
                <button aria-pressed={!compare} onClick={() => setCompare(false)}>
                  One run
                </button>
                <button aria-pressed={compare} onClick={() => setCompare(true)}>
                  Compare two
                </button>
              </div>
              <p>{session.about.summary}</p>
            </div>
            <div className={compare ? "stage two" : "stage"}>
              {replays.map((replay, i) => (
                <Side
                  key={i}
                  name={"AB"[i]!}
                  experiment={session.experiment}
                  condition={session.conditions[i]!}
                  replay={replay}
                  state={states[i]!}
                  cursor={cursor}
                  rows={rows}
                  pick={pick}
                  onChange={(condition) => {
                    const conditions: [Condition, Condition] = [...session.conditions];
                    conditions[i] = condition;
                    void change(session.workload, conditions);
                  }}
                />
              ))}
            </div>
          </main>

          <footer className="dock">
            <div className="transport">
              <div className="buttons">
                <button onClick={restart} title="Restart (Home)" aria-label="Restart">
                  <Icon d={ICONS.restart} />
                </button>
                <button onClick={() => step(-1)} title="Previous event (←)" aria-label="Previous event">
                  <Icon d={ICONS.back} />
                </button>
                <button className="play" onClick={toggle} title="Play or pause (space)" aria-label={playing ? "Pause" : "Play"}>
                  <Icon d={playing ? ICONS.pause : ICONS.play} />
                </button>
                <button onClick={() => step(1)} title="Next event (→)" aria-label="Next event">
                  <Icon d={ICONS.forward} />
                </button>
              </div>
              <output className="now num" aria-label="Simulated time">
                {clock(cursor.time, end)}
                <small>of {clock(end, end)}</small>
              </output>
              <select aria-label="Speed" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
                {SPEEDS.map((s) => (
                  <option key={s} value={s}>
                    {s}×
                  </option>
                ))}
              </select>
              <span className="rate">1 s = {duration(rate).replace(".0", "")} simulated</span>
              <button
                className="ghosted jump"
                disabled={!nextSplit}
                onClick={() => nextSplit && seek(nextSplit.time)}
                title="Next moment at which a waiting job has enough free GPUs, but not on one node (F)"
              >
                <span className="hatch" />
                {splits.length ? "Next fragmentation" : "No fragmentation"}
              </button>
              <select
                aria-label="Jump to a key moment"
                value=""
                onChange={(e) => {
                  const moment = keyMoments[Number(e.target.value)]!;
                  seek(moment.time);
                  const job = /job (\d+)/.exec(moment.label);
                  if (job) setSelected(Number(job[1]));
                }}
              >
                <option value="" disabled>
                  Jump to…
                </option>
                {keyMoments.map((m, i) => (
                  <option key={i} value={i}>
                    {clock(m.time, end)} · {compare && m.side !== null ? `${"AB"[m.side]}: ` : ""}
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
            <Timeline
              replays={replays}
              labels={session.conditions.map(labelOf)}
              cursor={cursor}
              lit={hovered ?? selected}
              onSeek={seek}
            />
          </footer>

          <aside className="rail">
            <Inspector
              replays={replays}
              states={states}
              counts={counts}
              time={cursor.time}
              end={end}
              exact={session.experiment.exactEstimates[session.workload] ?? false}
              oracle={session.conditions
                .slice(0, replays.length)
                .some(([policy]) => session.experiment.runs.find((r) => r.policy === policy)?.oracle)}
              selected={selected}
              onJump={seek}
            />
            <Results
              experiment={session.experiment}
              workload={session.workload}
              conditions={session.conditions.slice(0, replays.length)}
              replays={replays}
              states={states}
              time={cursor.time}
              end={end}
            />
          </aside>
        </>
      )}
    </div>
  );
}
