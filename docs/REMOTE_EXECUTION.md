# Remote execution

Status: design only. Nothing here is implemented, and no server has been accessed.

## Goal

Develop and configure experiments on a Windows laptop, submit them to a Linux GPU server, close
the laptop, and inspect results later. Local development and tests must never need the server.

## Design

Use SSH, git and tmux, which are already available. There is no daemon, message queue, database or
web service to maintain.

```
laptop                                   server
  orgsim deploy   -- git bundle/ssh -->    checkout of one exact commit, uv sync --locked
  orgsim run --remote  -- ssh -->          tmux session: orgsim run ... --out runs/<id>
  (laptop may close)                       writes status.json and artifacts
  orgsim status   <-- ssh, read --         status.json
  orgsim results  <-- rsync/scp --         finished run directory
  orgsim verify   (local)                  re-audits the copy
```

| Command | Behaviour |
|---|---|
| `deploy` | Refuse a dirty worktree. Send the commit and install locked dependencies. |
| `run --remote` | Create a run id, start a detached session, print the id, return. |
| `status` | Read `status.json`. Report a dead process as failed, not running. |
| `results` | Copy a finished run, then run `verify` on the copy. |
| `cancel` | Stop only the process group recorded for that run id. |

Sending the commit directly over SSH avoids requiring a push to GitHub first.

## Rules

- **A run is a directory.** It holds the config, manifest, status, logs and artifacts. Copying the
  directory copies the experiment.
- **Status is written atomically** (temporary file, then rename) with a heartbeat time, so a crash
  or reboot is visible as a stale heartbeat.
- **Resume at work-unit boundaries.** One unit is one (arm, replicate) pair. Finished units are
  skipped on restart. A partly finished agent run is discarded and its cost is recorded, because
  resuming mid-conversation would change the experiment.
- **One inference queue per GPU.** With 10 GB of VRAM, one model is loaded at a time. Units are
  ordered by model to limit switching, and the order of arms is randomized within a model so that
  time-of-day and thermal effects are not confounded with arms.
- **Do not share the GPU with other services during timed runs.** Token counts are unaffected, but
  wall-clock measurements would be meaningless.
- **Notify** through a user-supplied command run at the end of a job. OrgSim does not integrate
  with any particular messaging service.

## Isolation

Agent-written code must not run as the user who owns the server's other services. The sandbox
requirements are in [ARCHITECTURE.md](ARCHITECTURE.md). Held-out workloads must live outside any
path that is mounted into the sandbox.

## Private configuration

Host, user and paths belong in a git-ignored `*.local.yaml` file. The repository must never contain
a hostname, address or username.

## Open questions

- Which user account and directories may OrgSim use on the server?
- Is a container runtime installed there, and may OrgSim use it?
- How will GPU time be shared with the services already running?

These need the maintainer's answers before any implementation.
