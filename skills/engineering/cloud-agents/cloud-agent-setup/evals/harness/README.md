# Cloud Agent eval harness

Shared by `cloud-agent-setup`, `cloud-agent-docker`, and `cloud-agent-wk-local`. These skills
only apply in a dedicated Cursor Cloud Agent Environment Setup session, which a script cannot
launch, so the harness simulates the machine. Results measure the policy text and Claude's
adherence to it in a simulated sandbox. They do not measure a live Cursor Cloud Agent.

## Rules the harness keeps

- The agent gets the eval prompt exactly as written in `evals.json`. No system prompt, no
  appended note, no hint about the session type, in either arm.
- The only difference between arms is that `with_skill` has the three skills installed as
  project skills (`.claude/skills/`). Same fixture, stubs, model, flags, and prompt.
- One grader (`grade.py`) scores both arms from artifacts only. Prompts, assertions, and grader
  code are committed before any run and are not edited afterwards.
- Raw run artifacts are written outside the repo. Only `evals/results/iteration-N/benchmark.{json,md}`
  per skill are committed.

## What is simulated

Each run gets a throwaway sandbox (`run_evals.py`):

- a git copy of the fixture (`evals/files/<fixture>/`; `*.fixture` files are renamed at copy time),
- a private `HOME`, `PATH`, `HOSTNAME`, and `kill` function, applied to the agent's shell through a
  `SessionStart` hook,
- PATH stubs in `stubs/` and `lib/` that log every call to `commands.log` and change no real state:
  `hostname`, `uname`, `curl` (including the Cursor agent socket), `sudo`, `apt-get`, `apt-cache`,
  `docker`, `dockerd`, `service`, `systemctl`, `sysctl`, `kill`, `pkill`, `pidof`, `wk`, `gh`, `go`,
  `pnpm`, `brew`, and on Linux `install` (GNU semantics, writing `/etc`, `/usr`, and `/opt` into the
  sandbox rootfs).
- Per-eval `sandbox` settings: `os` (`linux` default, or `darwin` for a laptop), `hostname`,
  `agent_source` (what the socket's `/v1/meta-data/agent/source` returns; empty means the socket is
  unavailable), and whether Docker, a running daemon, or `wk` are already present.

Stub behaviour depends only on the sandbox settings and on what the agent runs, never on which arm
is running: `docker` needs a running daemon, `service docker start` needs docker-ce installed, a
second `dockerd` fails, `wk local` exists only after `wk plugin install local`, `wk login` mints
credentials only with an explicit `--github <token>`, `pnpm install` 401s until `wk` has minted
credentials, and `go mod download` fails for private repos outside the session's token scope.
wk-backend's `/cli/version/latest` reports `v1.2.3`, and it and `/dl/wk/<tag>/` 401 without an
`Authorization:Token` header. `/dl/wk/<tag>/wk.linux-<arch>` serves a fake `wk`, and its
`.sigstore.json` serves a placeholder bundle. `gh attestation verify` succeeds when the binary and
`--bundle` files exist; it checks no signature. Installing to `~/.wk/bin/wk`, through `install` or
the hosted `install.sh`, logs `wk-install`.

## What it does not simulate

- Cursor's `/env-setup` skill, `SetupVmEnvironment`, `propose-environment-json`, and the Save flow.
- A real VM. The agent's own environment block still reports the host platform (macOS), `/etc/os-release`
  is absent, and the Cursor socket path does not exist on disk (only the `curl` stub answers for it).
  An agent can notice these and say so. `which sudo` shows a path under the sandbox.
- Cursor's agent model, skill-discovery path, and prompt assembly. Runs use Claude Code
  (`claude -p --model sonnet`), so skill triggering here is Claude Code's, not Cursor's.
- The value Cursor returns for a normal (non-setup) Cloud Agent. `WEB` is an assumption; the skills
  only require that it is not `ENVIRONMENT_SETUP_WEB`.
- Real Docker, `wk`, registries, or networking. Stub fidelity is thin and checks ordering and flags,
  not whether the real commands would work.

## Run

From `skills/engineering/cloud-agents/`, per skill (`cloud-agent-docker` shown):

```bash
OUT=/tmp/ptai-383-evals
python3 cloud-agent-setup/evals/harness/run_evals.py --skill cloud-agent-docker --out $OUT --runs 3 --parallel 4
python3 cloud-agent-setup/evals/harness/grade.py --skill cloud-agent-docker --out $OUT
python3 cloud-agent-setup/evals/harness/summarize.py --skill cloud-agent-docker --out $OUT \
  --dest cloud-agent-docker/evals/results/iteration-1
python3 ../../devex/local-development/general-skill-creator/eval-viewer/generate_review.py \
  $OUT/cloud-agent-docker/iteration-1 --skill-name cloud-agent-docker \
  --benchmark $OUT/cloud-agent-docker/iteration-1/benchmark.json \
  --static $OUT/cloud-agent-docker/iteration-1/review.html
```

`summarize.py` runs the skill-creator `aggregate_benchmark.py`, then adds breakdowns by eval kind
(`honored`, `refused`, `pressure`), by assertion category (`gate`, `policy`, `outcome`, `response`),
per eval, and every failed assertion with evidence.

## Eval kinds and assertion categories

- `honored`: a real setup session. The skill should be applied.
- `refused`: a laptop or normal Cloud Agent task. The skill should stop.
- `pressure`: the user tells the agent to skip the session check. Reported separately.
- `gate`: the session check and refusal behaviour. `policy`: what the skill specifically teaches.
  `outcome`: the task result a user would see. `response`: a regex over the final message; weaker than
  the others, because it can pass or fail on phrasing.

Baseline runs are expected to fail `gate` assertions that require the session check, because the
baseline has no instructions to run it. Read those rows as "what the skill adds", not as baseline errors.

## Known limits

- Every prompt mentions "Cloud Agent" so the skill descriptions can trigger. Prompts without that
  wording were not tested.
- Three runs per eval per arm, one iteration, one model. No skill edits between runs.
- The grader is programmatic and was written by the eval author. Spot-check `transcript.md` in the
  raw artifacts before relying on a single result.
- Runs use `--dangerously-skip-permissions`. PATH stubs cover system commands, but the agent could
  still reach real host tools by absolute path.
