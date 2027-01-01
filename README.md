# ForkRace

![ForkRace logo](assets/logo.png)

**Stop guessing. Race the forks.**

Capture one Virtax machine **point**, fork it into identical machines, run a
different strategy on each, score them, **keep the winner**, clean up the
losers. Same starting state every time — so the result actually means
something.

> **Live race proven 30 Dec 2026.** Single-node Virtax 0.1.27 on a
> GitHub-hosted KVM runner: point `pnt_b968360d628222da9fbf` forked 3 ways,
> balanced 67 (exit 0) kept, aggressive 99 (exit 3) correctly loses.
> Run + artifact: https://github.com/agungvg/forkrace-virtax/actions/runs/52760498655
>
> **Honest labels, up front.** The web race is a **SIMULATION** and the CLI
> `demo` is a labelled fake-vx **SHIM** — neither is presented as live.
> The build VM has kernel 7.0 but no `/dev/kvm`, so `doctor` correctly
> reports **NOT-READY** there; the live race ran on a READY host instead.
> See [POC-REPORT.md](POC-REPORT.md) for the measured evidence.

![ForkRace thumbnail](assets/thumbnail.png)

## Why

Tuning a service usually means: change a flag, restart, eyeball a graph,
argue. Every test starts from a different machine state, so nobody knows
which change actually won. Virtax points fix the starting line: capture once,
fork N identical machines, and let the strategies race from exactly the same
state. ForkRace is the small, guardrailed engine that runs that race.

Use it for: config/profile tuning, benchmark A/B/C tests, migration rehearsals
(which approach survives?), agent strategy evaluation, and any "try 4 ways,
keep the best" workflow where the starting state must be identical.

## How it works

```mermaid
flowchart LR
    A[mch_base] -->|vx machine capture| B[pnt_ point]
    B -->|vx point wait| C{fork ×N}
    C -->|vx disk copy + vx machine create| D1[mch_ cautious]
    C -->|vx disk copy + vx machine create| D2[mch_ balanced]
    C -->|vx disk copy + vx machine create| D3[mch_ aggressive]
    D1 -->|vx machine exec| E[score: exit 0, then score_regex, then faster]
    D2 --> E
    D3 --> E
    E --> F[★ winner kept]
    E --> G[losers → pending_cleanup in race-report.json]
```

Only documented `vx` commands are used:

```text
vx machine capture <mch> --name X                              -> pnt_
vx point wait <pnt>
vx disk copy <dsk> --name X                                    -> dsk_
vx machine create <dsk> --point <pnt> --name X --net eth0=<net> -> mch_
vx machine exec <mch> -- cmd
vx network create --name X                                     -> net_
```

No delete command is in the documented set provided to this project, so
ForkRace never invents one: loser IDs are recorded in `race-report.json`
under `pending_cleanup` for operator removal, or you can pass your own
`--cleanup-cmd` template. The fake-vx shim implements a shim-only
`machine delete` so the demo/tests can prove the cleanup path — labelled
shim-only wherever it appears.

## Quickstart

Stdlib-only Python 3.9+. No dependencies, no install.

```bash
# 1. Can this host be a Virtax worker? (real checks, remediation included)
./forkrace.py doctor
./forkrace.py doctor --json

# 2. Dry-run plan: exact vx commands, nothing executed
./forkrace.py plan --strategies examples/strategies.example.json

# 3. Labelled SHIM race against the bundled fake-vx (not live Virtax)
./forkrace.py demo

# 4. Real race on a READY host with a real vx binary (explicit --yes)
./forkrace.py run --strategies my-strategies.json --yes
```

### Strategies file

```json
{
  "base_machine": "mch_yours",
  "disk": "dsk_yours",
  "network": "",
  "timeout_seconds": 180,
  "strategies": [
    {"name": "cautious",   "command": "sh -c './bench.sh --profile cautious'",
     "score_regex": "score=([0-9.]+)"},
    {"name": "aggressive", "command": "sh -c './bench.sh --profile aggressive'",
     "score_regex": "score=([0-9.]+)", "timeout_seconds": 300}
  ]
}
```

Scoring: **exit 0 first**, then higher extracted score, then faster wall
time. A crashed strategy with a huge score still loses — see the `broken`
racer in the demo (score 99, exit 3, correctly beaten by `balanced` at 67).

## Guardrails

| Guardrail | Value |
|---|---|
| Forks per race | 2–8 (hard cap) |
| Per-strategy timeout | ≤ 600s (hard cap), enforced on exec |
| Live execution | refuses without explicit `--yes` |
| Plan mode | dry-run by default, prints exact commands |
| Winner rule | must exit 0 |
| Cleanup | losers always recorded; never silently dropped |
| Failure mid-race | forks created so far are cleaned up / recorded, report still written |
| Invented commands | none — documented `vx` shapes only |

## Web demo (SIMULATION)

Open `web/index.html` in any browser — single file, no build, mobile-first.
Pick 2–6 strategies, hit **RACE**, watch the forks split and run, get a
winner stamp, download a share-card PNG, and flip the interactive doctor
checklist (it starts set to this build VM's real, NOT-READY state).
Reduced-motion is respected and toggleable.

![Web demo, desktop](assets/preview-desktop.png)
![Web demo, mobile](assets/preview-mobile.png)

## Evidence (honest)

| Claim | Evidence | Status |
|---|---|---|
| CLI engine works end-to-end | `./forkrace.py demo` shim race: capture `pnt_000001`, 4 forks, winner `balanced` score 67, crashed 99 correctly loses, losers cleaned via shim-only delete | ✅ SHIM |
| Tests pass | `python3 -m unittest discover -s tests` → **30 tests, OK** (doctor logic, plan + guardrails, ID parsing, scoring, full shim race, cleanup on failure) | ✅ |
| Doctor tells the truth | On build VM: kernel 7.0 PASS, glibc 2.39 PASS, `/dev/kvm` FAIL, vmx/svm FAIL → **NOT-READY** with remediation | ✅ real host |
| Plan prints exact commands | `./forkrace.py plan --strategies examples/strategies.example.json` (14 steps) | ✅ dry-run |
| Web demo playable | `web/index.html`, screenshots in `assets/`, JS syntax-checked, share-card PNG download | ✅ SIMULATION |
| Demo video | `demo.mp4`, 48s 1920×1080, live-proof scenes (timing tower, point ID, exit-3 void) | ✅ LIVE |
| Live Virtax race | **PROVEN 2026-12-30** on a GitHub-hosted Ubuntu 26.04 runner (kernel 7.0, /dev/kvm, svm): single-node Virtax 0.1.27 cluster up, busybox base machine, point `pnt_b968360d628222da9fbf`, 3 forks exec'd live — cautious 41 exit 0, balanced 67 exit 0 (WINNER), aggressive 99 exit 3 correctly loses. Run: https://github.com/agungvg/forkrace-virtax/actions/runs/52760498655 (artifact `forkrace-live-proof` = logs + race-report.live.json). Reproduce: `.github/workflows/live-kvm.yml` + `scripts/live-race.sh`. Web demo remains labelled SIMULATION, CLI demo SHIM. | ✅ LIVE |

Full commands and outputs: [POC-REPORT.md](POC-REPORT.md).

## Virtax integration notes

- Primitives used: **machine** (capture/create/exec), **point** (wait),
  **disk** (copy), **network** (create, shared `eth0` for all forks).
- IDs are parsed from `vx` stdout by prefix (`mch_`/`pnt_`/`dsk_`/`net_`),
  so extra human-readable output from the real CLI is fine.
- Point is captured **once** and waited on before any fork is created —
  every racer starts from the identical captured state.
- Each fork gets its **own disk copy**, so strategies cannot contaminate
  each other's filesystem.
- Worker requirements checked by `doctor`: kernel ≥ 6.17, `/dev/kvm`
  present + writable, glibc ≥ 2.34, x86_64, vmx/svm flags, RAM/disk headroom.

## Repo layout

```text
forkrace.py                  CLI: doctor / plan / run / demo (stdlib only)
fake-vx                      labelled SHIM of the documented vx commands
examples/                    strategies example + sample shim race report
tests/test_forkrace.py       30 unittest tests
web/index.html               playable SIMULATION (single file)
assets/                      logo, thumbnail, previews (PNG)
tools/make_assets.py         regenerate logo/thumbnail (PIL)
tools/make_video.py          regenerate demo.mp4 (PIL + ffmpeg)
demo.mp4                     48s demo video (live-proof scenes)
PITCH.md · POC-REPORT.md · DEMO-SCRIPT.md · SUBMISSION-DRAFT.md
```

## Author

Agung Premana (Lyso) — GitHub [@agungvg](https://github.com/agungvg).
Built for the Virtax hackathon. MIT license.
