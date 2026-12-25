# Datasets

Status: researched 2026-12-24 from READMEs, schema files, scripts and papers. **No trace has been
downloaded.** "User-reported" marks figures from unanswered GitHub issues. Check them on first load.

## Choice of traces

Approved by the maintainer on 24 December 2026, and confirmed again with the viewer milestone. **Downloading still needs separate approval.** The project was
planned around Alibaba GPU v2020; the evidence favoured a different order:

| Role | Dataset | Why |
|---|---|---|
| Primary | SenseTime Helios | Explicit submit, start, end and state fields. The real scheduler was non-preemptive FIFO, so the simulator can be tested against observed delays. 36 MB. CC BY 4.0. |
| Later, to test generalization | Alibaba GPU v2020 | Different operator, mixed GPU types, fractional requests. |
| Optional third | Acme Seren | 2023 A100 cluster with LLM workloads. |

Swap the first two if heterogeneous hardware or GPU sharing becomes a core claim. Helios cannot
test either. Until a trace is loaded, all results use synthetic workloads.

## Alibaba cluster-trace-gpu-v2020

Sources: [repository][r20] and Weng et al., *MLaaS in the Wild*, NSDI 2022 ([paper][p20]).

### License

- The trace directory contains a [CC BY 4.0 license][r20lic], which permits redistribution with
  attribution. The README does not mention it, and the archives are hosted outside the repository.
- The [root README][rootreadme] says the traces may be used "as long as it is for reseach or study
  purpose" [sic], a limit CC BY 4.0 does not contain.
- The bundled simulator has no code license. Do not copy it.

Policy: never commit trace files. Provide a downloader that checks published SHA-256 sums. Give
attribution. Keep any derived sample under CC BY 4.0 with its own notice, not under Apache 2.0.

### Tables

About 1.46 GB compressed in total. CSVs have no header row; column names are in `.header` files.

| Table | Compressed | Columns |
|---|---:|---|
| `pai_job_table` | 62 MB | job_name, inst_id, user, status, start_time, end_time |
| `pai_task_table` | 36 MB | job_name, task_name, inst_num, status, start_time, end_time, plan_cpu, plan_mem, plan_gpu, gpu_type |
| `pai_instance_table` | 695 MB | job_name, task_name, inst_name, worker_name, inst_id, status, start_time, end_time, machine |
| `pai_sensor_table` | 406 MB | job_name, task_name, worker_name, inst_id, machine, gpu_name, cpu_usage, gpu_wrk_util, avg_mem, max_mem, avg_gpu_wrk_mem, max_gpu_wrk_mem, read, write, read_count, write_count |
| `pai_group_tag_table` | 55 MB | inst_id, user, gpu_type_spec, group, workload |
| `pai_machine_spec` | 30 KB | machine, gpu_type, cap_cpu, cap_mem, cap_gpu |
| `pai_machine_metric` | 207 MB | worker_name, machine, start_time, end_time, machine_cpu_iowait, machine_cpu_kernel, machine_cpu_usr, machine_gpu, machine_load_1, machine_net_receive, machine_num_worker, machine_cpu |

Replay needs only the job, task, instance, group and machine-spec tables (about 848 MB).

A job has many tasks and a task has many instances. `job_name` joins job, task, instance and sensor.
Despite its name, `inst_id` identifies a job; the README says to treat it as `job_id`.

### Traps

- **Units.** `plan_gpu` and `plan_cpu` are percentages (50.0 is half a GPU) and are *per instance*, so
  multiply by `inst_num`. Machine capacities are whole GPUs and cores.
- **GPU type.** `gpu_type` is what the original scheduler *assigned*. `gpu_type_spec` is what the job
  *required*, and is usually empty. Using the first as a constraint copies the old scheduler's choices.
- **Time.** Seconds with a constant subtracted. Read as Unix time in UTC+8, time of day and weekday
  are correct but dates are fake.
- **Status.** Only `Terminated` means success. The others are `Running`, `Failed` and `Waiting`.
- **Utilization.** Sensor values are lifetime averages or maxima, not time series.

### Queueing delay

Recoverable, but the sources define it differently:

| | Definition | Source |
|---|---|---|
| A | earliest `task.start_time` - `job.start_time` | README, which defines `job.start_time` as *submission* time |
| B | earliest `instance.start_time` - `task.start_time` | The authors' analysis script; matches the paper's wording |
| C | earliest `instance.start_time` - `job.start_time` | A + B |

Use C, because it does not depend on what `task.start_time` means. Report all three on first load.
C may include launch overhead as well as waiting for resources.

### Known data problems

- User-reported ([issue 198][i198]): of 1,261,050 task rows, 223,965 lack `plan_gpu` and another
  299,948 lack `end_time`, leaving about 58% with both. Acme's summary file independently
  matches the first count. **This is the largest threat to using the trace.** Dropping these jobs
  lowers the load, and the loss is probably not random.
- There are no fields for gang scheduling, locality, priority, quota, deadlines or user runtime
  estimates, and no record of machines joining or leaving. The paper says about 85% of instances need
  gang scheduling, so it must be assumed from `inst_num > 1`.
- The bundled simulator is not a faithful replay by default. It samples 20,000 jobs, overwrites
  arrival times, models one very large node, and its "FIFO" lets later jobs overtake.

## Why counterfactual replay is limited

Replay asks "what if another policy had scheduled these jobs?" It assumes that each job's runtime,
size and arrival would have been the same. That is false in known ways:

1. **Runtime depends on GPU type.** The paper cites 1.1x to 8x between generations. Each job was seen
   on one type, and assignment was not random.
2. **Runtime depends on placement and neighbours.** The paper reports 10.5x from NVLink for one model
   and up to 28% slowdown from CPU contention. Dense packing looks better in replay than in reality.
3. **Arrivals react to delay.** Users resubmit, cancel and chain jobs. The trace does not record this.
4. **Durations are not always demand.** Failed and killed jobs stopped for other reasons.
5. **The trace is cut at both ends**, which mostly affects long jobs.
6. **Hidden constraints** (quota, priority, locality) shaped the observed schedule.

Rules that follow:

- Compare simulated policies only with other simulated policies, never with observed history.
- First simulate the original policy and report how well it reproduces observed delays. If it does
  not, say so beside every result from that trace.
- Test sensitivity to runtime changes and interference.
- Report results with and without imputed jobs.

## SenseTime Helios

[Repository][helios], [paper][heliospaper]. Four clusters (Venus, Earth, Saturn, Uranus), 6,416 GPUs,
3,362,981 jobs of which 1,580,464 use GPUs, April to September 2020.

- Slurm with FIFO inside each virtual cluster (VC), gang-scheduled, exclusive GPUs, no preemption. This
  is close to the current engine: each VC can be simulated as its own cluster of nodes. Whether jobs had to be
  colocated must be checked in the paper and data before ingestion.
- `cluster_gpu_number.csv` gives GPUs per VC per day. The engine assumes fixed capacity, so ingestion
  must either choose periods of constant capacity or the engine must learn capacity changes.
- No GPU type per job and no user runtime estimate. Time zone and per-cluster date coverage are
  unconfirmed.

## Other traces

| Dataset | Period | Submit / start / duration | User estimate | License | Notes |
|---|---|---|---|---|---|
| [Acme][acme] | Mar-Aug 2023 | yes / yes / yes | no | CC BY 4.0 | A100, LLM era. Recompute durations: some examples include queueing. |
| [Philly][philly] | Aug-Dec 2017 | yes / per attempt / per attempt | no | CC BY 4.0 | Machine list contradicts the job log (user-reported). |
| [Alibaba v2023][a23] | not stated | yes / yes / partly | no | none found | 8,152 tasks; useful for fractional placement. |
| [Alibaba v2026 (ASI)][a26] | 185 days | no / hour only / yes | no | none found | No submit time, so it cannot be replayed. |
| [Alibaba v2026 spot-gpu][aspot] | not stated | yes / no / yes | no | none found | No observed delay to validate against. |
| [MIT Supercloud][mit] | unverified | yes / yes / derivable | yes | CC BY-NC-ND 4.0 | The license forbids sharing derivatives. |
| [PM100][pm100] | May-Oct 2020 | yes / yes / yes | yes | CC BY 4.0 | Filtered to exclusive jobs; use for estimate error, not load. |
| [NREL Eagle][eagle] | 2018-2023 | yes / yes / yes | yes | CC BY 4.0 | Mostly CPU jobs; use for estimate error. |

None of the large production GPU traces includes user runtime estimates. Estimate-based policies
therefore need either a predictor trained only on jobs that have *already finished* at decision time,
or an error distribution borrowed from PM100 or Eagle and labelled synthetic.

## Proposed split

Always split by submit time, never at random.

| | Development | Validation | Held-out |
|---|---|---|---|
| Helios Venus, Earth, Saturn | Apr-Jun 2020 | Jul | Aug-Sep |
| Helios Uranus | | | whole cluster |
| Alibaba (trace seconds) | 1,094,400-3,513,600 | 3,513,600-4,723,200 | 4,723,200-5,846,400 |

In each window the first 7 days are warm-up and are not scored; the window is then run until it drains.
The Alibaba boundaries rest on a user-reported minimum timestamp. Confirm them, and Helios's date
coverage, before freezing the split. Then record file hashes and do not change it.

These traces are public, so a language model may have seen them. Hide dataset names, dates and
published findings from agents.

## Ingestion requirements (not implemented)

Convert to the `Workload` schema; round times to integer seconds; count and report every excluded row
by reason; never drop a job silently; record the source file's hash and the converter version.

[r20]: https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2020
[r20lic]: https://github.com/alibaba/clusterdata/blob/master/cluster-trace-gpu-v2020/LICENSE
[rootreadme]: https://github.com/alibaba/clusterdata/blob/master/README.md
[p20]: https://www.usenix.org/system/files/nsdi22-paper-weng.pdf
[i198]: https://github.com/alibaba/clusterdata/issues/198
[helios]: https://github.com/S-Lab-System-Group/HeliosData
[heliospaper]: https://arxiv.org/abs/2109.01313
[acme]: https://github.com/InternLM/AcmeTrace
[philly]: https://github.com/msr-fiddle/philly-traces
[a23]: https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2023
[a26]: https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2026
[aspot]: https://github.com/alibaba/clusterdata/tree/master/cluster-trace-v2026-spot-gpu
[mit]: https://registry.opendata.aws/dcc/
[pm100]: https://zenodo.org/records/10127767
[eagle]: https://data.openei.org/submissions/5860
