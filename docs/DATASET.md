# Datasets

Status: **Helios is downloaded, converted and split** (2026-12-24); see [Helios in OrgSim](#helios-in-orgsim). The other
traces were only researched, from READMEs, schema files, scripts and papers. "User-reported" marks figures from
unanswered GitHub issues. Check them on first load.

## Choice of traces

Approved by the maintainer on 24 December 2026. Downloading any trace but Helios needs separate approval. The project was
planned around Alibaba GPU v2020; the evidence favoured a different order:

| Role | Dataset | Why |
|---|---|---|
| Primary | SenseTime Helios | Explicit submit, start, end and state fields. The real scheduler was non-preemptive FIFO, so the simulator can be tested against observed delays. 36 MB. CC BY 4.0. |
| Later, to test generalization | Alibaba GPU v2020 | Different operator, mixed GPU types, fractional requests. |
| Optional third | Acme Seren | 2023 A100 cluster with LLM workloads. |

Swap the first two if heterogeneous hardware or GPU sharing becomes a core claim. Helios cannot
test either.

## Helios in OrgSim

Four GPU clusters at SenseTime (Venus, Earth, Saturn, Uranus), April to September 2020. [Repository][helios],
[paper][heliospaper] (Hu et al., SC 2021, doi 10.1145/3458817.3476223).

### Source and license

| | |
|---|---|
| File | `data.zip`, 36,437,672 bytes, from the authors' repository at commit `159f0ca` |
| SHA-256 | `3d22a5f6c0ae669e2fcbfe4200fa9c48664507bc397c677bad8f085222c032ac` (the converter refuses anything else) |
| License | CC BY 4.0. The README asks users to cite the paper and welcomes academic use |
| In Git | Only `configs/helios_split.json`: names, sizes and hashes of the workloads. No rows of the trace |

To reproduce it, download [the archive][heliosfile] to `data/helios/data.zip`, then:

```
uv run python -m orgsim.helios data/helios/data.zip data/helios/workloads
```

This takes about half a minute and stops with an error if any workload differs from the committed split.

### What a workload is

**One virtual cluster (VC) in one calendar month.** A VC is a group of 8-GPU nodes that belongs to one team and has its own
queue. Nodes are not shared between VCs, so each VC is a small independent cluster, 16 to 328 GPUs here.

How the parts of the trace map to the simulator:

| Helios | OrgSim | Quality |
|---|---|---|
| Submit, start and end times | Arrival, and runtime = end - start | Exact, in seconds |
| GPUs requested | The same | Exact |
| VC capacity per day | Number of 8-GPU nodes | Exact; only months in which it did not change |
| Whole GPUs, no preemption, one queue per VC | The same | Matches the paper |
| Jobs packed "into as few nodes as possible" | `colocated` for every multi-GPU job | Matches the paper. 0.04 to 0.2% of jobs used more nodes than needed; they are kept, and counted as `spread_wider` |
| Jobs running or queued when the month begins | Added at the start; running ones with the time they had left | Exact, so months do not begin with an empty cluster |
| Failed and cancelled jobs | Kept with their recorded runtime | They did hold GPUs, but under another schedule they might have ended differently |
| **Runtime estimates** | **None in the trace. Predicted from the user's earlier jobs** | **An assumption, see below** |
| **CPU jobs and CPU limits** | **Left out** (1.78 million CPU jobs) | **Lost.** They ran on the same clusters, so a GPU job may have waited for CPUs |
| **Jobs cancelled while waiting** | **Not in the trace** | **Lost.** Real queues were longer than they look |
| **Node failures and maintenance** | **Not in the trace** | **Lost** |
| GPU type | Not in the trace per job | Lost. Each VC is treated as uniform |

**Estimates.** Each job is predicted to run as long as the mean of the last two finished jobs of the same user with the
same number of GPUs; failing that, of the same user; failing that, of the same VC. Only jobs that had finished when it was
submitted count. [Tsafrir et al. 2007][tsafrir] use the last two jobs of the user. Six such rules were compared on the
development months and none was clearly better. The predictions are poor: depending on the cluster, 47 to 85% are within a
factor of two, and about half to two thirds of the jobs of over an hour are predicted at under half their runtime.
One small leak remains: "finished" refers to the recorded history, and a simulated schedule may finish those jobs at other times.

### What was excluded

A VC-month is used only if its capacity was constant and not zero, at least 500 GPU jobs were submitted (so that five lie
beyond P99), and those jobs asked for at least 50% of its GPU time. The rules were fixed before any policy was run.

| | Development | Validation | Held-out |
|---|---:|---:|---:|
| Workloads used | 69 | 27 | 130 |
| Jobs submitted in them | 390,474 | 158,672 | 636,289 |
| Median load | 84% | 80% | 83% |
| VC-months excluded | 103 | 35 | 97 |
| Jobs in those | 183,003 (32%) | 96,184 (38%) | 115,252 (15%) |
| - capacity changed | 48 | 17 | 45 |
| - under 500 jobs | 36 | 13 | 34 |
| - load under 50% | 16 | 4 | 17 |
| - no capacity recorded | 3 | 1 | 1 |

Also outside: 590 GPU jobs from before April. **Results therefore describe busy VCs of constant size, not Helios as a whole.**

### Split

Always by submission time, never at random.

| | Development | Validation | Held-out |
|---|---|---|---|
| Venus, Earth, Saturn | Apr-Jun | Jul | Aug-Sep 27 |
| Uranus | | | whole cluster |

- **Development** is for building and tuning. **Validation** is for choosing between finished candidates. **Held-out** is
  for one final evaluation.
- **No policy has been run on a held-out workload.** The study scripts refuse to load that split. Only file integrity checks and
  what the converter records, such as the number of jobs and the load, have been seen.
- 29 of the 55 held-out VCs also appear in development, in earlier months. The other 26 are new, 14 of them
  from Uranus. Report the two groups separately.
- **Secrecy is limited.** The trace is public, and a language model may have read about it. Workloads contain new job ids and
  times that start at zero. Do not tell an agent the dataset, the cluster or the month.

### Does the simulator reproduce what happened?

Only in part. `studies/helios_fidelity.py` simulates the 69 development workloads and compares each job's wait with the
recorded one. The paper describes the scheduler as first-in-first-out within each VC.

| Policy | Mean of workload mean waits | Median ratio to recorded | Within 2x of recorded | Rank correlation |
|---|---:|---:|---:|---:|
| Recorded | 1,939 s | | | |
| `fifo` | 24,313 s | 5.63 | 15 of 66 | 0.47 |
| `fifo_skip` | 3,567 s | 1.14 | 46 of 66 | 0.78 |
| `easy_backfill` | 4,229 s | 1.52 | 40 of 66 | 0.66 |

- **The real scheduler was not strict FIFO.** Of the jobs that waited over a minute, 34% were overtaken by a job submitted
  later. Skip-ahead FIFO describes the data much better.
- With it, 74% of simulated waits are within a minute of the recorded ones, but most of those jobs hardly waited. On 20 of
  66 workloads the mean wait is off by more than 2x, and on average the simulator makes queues longer than they were.
- **So: use Helios for realistic arrivals, sizes and runtimes. Do not claim that OrgSim predicts waits in the real cluster.** Compare
  simulated policies only with each other.

### Are the workloads useful for testing schedulers?

Not as recorded: there is too little waiting to improve. Scaling the arrivals to 90% load fixes this and makes them
semi-synthetic. See [EXPERIMENTS.md](EXPERIMENTS.md#headroom-how-much-could-a-better-scheduler-gain).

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
  not, say so beside every result from that trace. For Helios it does so only in part.
- Test sensitivity to runtime changes and interference.
- Report results with and without imputed jobs.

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

## Proposed Alibaba split

Trace seconds: development 1,094,400-3,513,600, validation 3,513,600-4,723,200, held-out 4,723,200-5,846,400. The
boundaries rest on a user-reported minimum timestamp. Confirm them before freezing the split.

## Ingestion requirements for any further trace

Convert to the `Workload` schema; round times to integer seconds; count and report every excluded row
by reason; never drop a job silently; record the source file's hash and the converter version.

[r20]: https://github.com/alibaba/clusterdata/tree/master/cluster-trace-gpu-v2020
[r20lic]: https://github.com/alibaba/clusterdata/blob/master/cluster-trace-gpu-v2020/LICENSE
[rootreadme]: https://github.com/alibaba/clusterdata/blob/master/README.md
[p20]: https://www.usenix.org/system/files/nsdi22-paper-weng.pdf
[i198]: https://github.com/alibaba/clusterdata/issues/198
[heliosfile]: https://raw.githubusercontent.com/S-Lab-System-Group/HeliosData/159f0caeec16600b9b6017862952a36aae01c43f/data.zip
[tsafrir]: https://www.cs.huji.ac.il/~feit/papers/Pred07TPDS.pdf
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
