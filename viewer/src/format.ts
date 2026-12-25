import type { Condition } from "./artifact";
import type { Track } from "./replay";

const NAMES: Record<string, string> = {
  fifo: "FIFO",
  fifo_skip: "Skip-ahead FIFO",
  easy_backfill: "EASY backfill",
  easy_sjbf: "EASY, shortest first",
  conservative_backfill: "Conservative backfill",
  sjf_estimate: "SJF",
  sjf_skip: "SJF Skip",
  sjf_oracle: "SJF, true runtimes",
  sjf_skip_oracle: "SJF Skip, true runtimes",
  first_fit: "First fit",
  best_fit: "Best fit",
  worst_fit: "Worst fit",
};
export const nameOf = (id: string) => NAMES[id] ?? id;
export const labelOf = ([policy, placement]: Condition) => `${nameOf(policy)}, ${nameOf(placement).toLowerCase()}`;

/** A length of time in the largest unit that keeps it readable. */
export function duration(seconds: number | null | undefined): string {
  if (seconds == null) return "–";
  if (seconds < 120) return `${Number.isInteger(seconds) ? seconds : seconds.toFixed(1)} s`;
  if (seconds < 7200) return `${(seconds / 60).toFixed(1)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

/** A moment on the simulated clock: plain seconds for short runs, h:mm:ss for long ones. */
export function clock(time: number, end: number): string {
  const t = Math.floor(time);
  if (end < 600) return `${t} s`;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(Math.floor(t / 3600))}:${pad(Math.floor(t / 60) % 60)}:${pad(t % 60)}`;
}

export const percent = (share: number | null | undefined) =>
  share == null ? "–" : `${(100 * share).toFixed(1)}%`;
export const rate = (value: number | null | undefined) => (value == null ? "–" : value.toFixed(1));
export const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
export const need = ({ job, maxNodes }: Track) =>
  plural(job.gpus, "GPU") +
  (job.colocated && job.gpus > 1 ? ` on ${maxNodes === 1 ? "one node" : `${maxNodes} nodes`}` : "");

/**
 * Neighboring colors are told apart under the common forms of color blindness (checked with a
 * validator). Orange is left out: it always means capacity lost to node boundaries. Colors
 * repeat after eight jobs, so a job is also identified by its number.
 */
const PALETTE = ["#3478ce", "#d877b0", "#008673", "#a18cde", "#34823b", "#3ea9ce", "#974391", "#32b487"];
const DARK_INK = new Set(["#d877b0", "#a18cde", "#3ea9ce", "#32b487"]);
export const colorOf = (order: number) => PALETTE[order % PALETTE.length]!;
export const inkOf = (order: number) => (DARK_INK.has(colorOf(order)) ? "#0c0d0e" : "#ffffff");
