/** Reads the files written by `orgsim compare --out DIR`. Nothing here computes a result. */

export const SCHEMA_VERSION = 4;

export type Condition = readonly [policy: string, placement: string];
export type EventKind = "submitted" | "started" | "completed" | "drained" | "horizon" | "stalled";

export interface Job {
  id: number;
  submit: number;
  gpus: number;
  /** True runtime. Only oracle policies see it; the viewer shows it as hindsight. */
  runtime: number;
  estimate: number;
  colocated: boolean;
}

export interface SimEvent {
  time: number;
  kind: EventKind;
  jobId: number | null;
  gpuIds: number[];
}

export interface WaitGroup {
  group: string;
  jobs: number;
  mean_wait: number;
}

/** The metrics the viewer shows, as recorded by the evaluator. Null means it withheld them. */
export interface Metrics {
  outcome: string;
  jobs_unfinished: number;
  jobs_not_submitted: number;
  mean_jct: number | null;
  mean_wait: number | null;
  p99_wait: number | null;
  max_wait: number | null;
  p99_bounded_slowdown: number | null;
  gpu_allocation: number | null;
  throughput_per_hour: number | null;
  fragmentation_share: number | null;
  wait_by_gpus: WaitGroup[] | null;
}

export interface RunInfo {
  workload: string;
  policy: string;
  placement: string;
  oracle: boolean;
  metrics: Metrics;
}

export interface Experiment {
  nodes: number[];
  workloads: string[];
  exactEstimates: Record<string, boolean>;
  runs: RunInfo[];
  limitPercent: number;
  /** P99 wait relative to EASY on the same workload and placement, by run key. */
  waitRatios: Map<string, number | null>;
  read: ReadFile;
}

export type ReadFile = (path: string) => Promise<string>;

export class ArtifactError extends Error {}

export const runKey = (workload: string, [policy, placement]: Condition) =>
  `${workload}/${policy}/${placement}`;

function parseJson(text: string, file: string): any {
  try {
    return JSON.parse(text);
  } catch {
    throw new ArtifactError(`${file} is not valid JSON.`);
  }
}

export async function loadExperiment(read: ReadFile): Promise<Experiment> {
  const data = parseJson(await read("results.json"), "results.json");
  const version = data?.schema_version;
  if (version !== SCHEMA_VERSION) {
    throw new ArtifactError(
      `This run uses schema version ${version ?? "(none)"}. The viewer reads version ${SCHEMA_VERSION}. ` +
        "Record the run again with this version of OrgSim.",
    );
  }
  const nodes = data.cluster?.nodes;
  if (!Array.isArray(nodes) || !nodes.length || !nodes.every((n) => Number.isInteger(n) && n > 0)) {
    throw new ArtifactError("results.json does not describe a cluster.");
  }
  if (!Array.isArray(data.runs) || !data.runs.length || typeof data.workloads !== "object") {
    throw new ArtifactError("results.json lists no runs.");
  }
  return {
    nodes,
    workloads: Object.keys(data.workloads),
    exactEstimates: Object.fromEntries(
      Object.entries<any>(data.workloads).map(([name, w]) => [name, w.estimates_are_exact]),
    ),
    runs: data.runs,
    limitPercent: data.objective.limit_percent,
    waitRatios: new Map(
      data.objective.checks.map((c: any) => [
        runKey(c.workload, [c.policy, c.placement]),
        c.wait_ratio,
      ]),
    ),
    read,
  };
}

export async function loadJobs(experiment: Experiment, workload: string): Promise<Job[]> {
  const file = `workloads/${workload}.json`;
  const data = parseJson(await experiment.read(file), file);
  if (!Array.isArray(data?.jobs)) throw new ArtifactError(`${file} has no jobs.`);
  return data.jobs.map((job: any) => ({
    id: job.job_id,
    submit: job.submit_time,
    gpus: job.gpus,
    runtime: job.runtime,
    estimate: job.estimate,
    colocated: job.colocated ?? false,
  }));
}

const KINDS = new Set(["submitted", "started", "completed", "drained", "horizon", "stalled"]);

export async function loadEvents(
  experiment: Experiment,
  workload: string,
  condition: Condition,
): Promise<SimEvent[]> {
  const file = `events/${runKey(workload, condition)}.jsonl`;
  const lines = (await experiment.read(file)).split("\n").filter((line) => line.trim());
  return lines.map((line, i) => {
    const event = parseJson(line, `${file}, line ${i + 1},`);
    if (!KINDS.has(event.kind) || !Number.isInteger(event.time) || !Array.isArray(event.gpu_ids)) {
      throw new ArtifactError(`${file}, line ${i + 1}, is not an OrgSim event.`);
    }
    return { time: event.time, kind: event.kind, jobId: event.job_id, gpuIds: event.gpu_ids };
  });
}

/** Files served next to the viewer. */
export const fromUrl =
  (base: string): ReadFile =>
  async (path) => {
    const response = await fetch(`${base}/${path}`);
    // A development server answers unknown paths with the app's own page.
    if (!response.ok || response.headers.get("content-type")?.includes("text/html")) {
      throw new ArtifactError(`${path} is missing.`);
    }
    return response.text();
  };

/** A run directory chosen on this computer. The files stay in the browser. */
export function fromFolder(files: FileList): ReadFile {
  const byPath = new Map(
    [...files].map((file) => [file.webkitRelativePath.split("/").slice(1).join("/"), file]),
  );
  return async (path) => {
    const file = byPath.get(path);
    if (!file) throw new ArtifactError(`${path} is missing. Choose a folder written by --out.`);
    return file.text();
  };
}
