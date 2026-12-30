# ForkRace — POC report (measured evidence)

Date: 26 Dec 2026 · Author: Agung Premana (Lyso), GitHub @agungvg
Build host: Linux VM, kernel `7.0.0-58-generic`, x86_64, glibc 2.39,
**no `/dev/kvm`**, no `vx` binary on PATH.

> Nothing in this report is a live Virtax result. The CLI demo is a labelled
> **SHIM** run, the web demo is a labelled **SIMULATION**, and the doctor
> output below is a real measurement of the build host.

## 1. Doctor — real host checks

Command: `./forkrace.py doctor` (exit code 1 = NOT-READY)

```text
ForkRace doctor — can this host be a Virtax worker?
  [PASS] kernel >= 6.17                   kernel 7.0.0-58-generic
  [FAIL] /dev/kvm present + writable      /dev/kvm does not exist on this host
  [PASS] glibc >= 2.34                    glibc 2.39
  [PASS] architecture                     arch x86_64
  [FAIL] CPU virt flags (vmx/svm)         no vmx/svm flag visible in /proc/cpuinfo
  [PASS] RAM >= 4 GiB                     RAM 7.8 GiB
  [PASS] disk free >= 10 GiB              disk free 43.2 GiB (home filesystem)
  [WARN] vx CLI on PATH                   vx not found on PATH

Verdict: NOT-READY  (failing: /dev/kvm present + writable, CPU virt flags (vmx/svm))
```

Conclusion: this VM cannot be a Virtax worker (no nested virtualization).
ForkRace says so plainly instead of pretending — that is the point of
`doctor`. `plan` and `demo` work here; `run` needs a READY host + real `vx`.

## 2. Plan — dry-run, exact documented commands

Command: `./forkrace.py plan --strategies examples/strategies.example.json`
→ 14 steps: capture once → point wait → network create → per strategy
(disk copy → machine create `--point … --net eth0=…` → machine exec) →
score → cleanup-losers note. Nothing executed; guardrails printed
(max 8 forks, timeout cap 600s).

## 3. Demo — labelled SHIM race, end-to-end

Command: `./forkrace.py demo` (exit code 0). Engine runs against bundled
`fake-vx` shim; every log line is prefixed `[SHIM]`.

```text
[SHIM] capture: … machine capture mch_demo_base --name forkrace-point -> pnt_000001
[SHIM] wait: vx point wait pnt_000001 -> exit 0
[SHIM] network: vx network create --name forkrace-net -> net_000001
[SHIM] fork cautious:   disk copy -> dsk_000001 · machine create -> mch_000001
[SHIM] exec cautious:   exit 0 score 41.0
[SHIM] fork balanced:   disk copy -> dsk_000002 · machine create -> mch_000002
[SHIM] exec balanced:   exit 0 score 67.0
[SHIM] fork aggressive: disk copy -> dsk_000003 · machine create -> mch_000003
[SHIM] exec aggressive: exit 0 score 58.0
[SHIM] fork broken:     disk copy -> dsk_000004 · machine create -> mch_000004
[SHIM] exec broken:     exit 3 score 99.0
[SHIM] WINNER: balanced (mch_000002) score=67.0
[SHIM] cleanup (loser): … machine delete mch_000001 -> ok   (shim-only delete)
[SHIM] cleanup (loser): … machine delete mch_000003 -> ok
[SHIM] cleanup (loser): … machine delete mch_000004 -> ok
[SHIM] report written: race-report.json
```

Key proof points:

- Point captured **once** (`pnt_000001`); all 4 forks created from it.
- `broken` scored 99 but exited 3 → correctly **loses** to `balanced` (67).
- Winner kept; 3 losers cleaned up via the shim-only delete; report written
  with `"mode": "shim"` and an honesty field. Sample:
  `examples/race-report.shim-sample.json`.

## 4. Tests

Command: `python3 -m unittest discover -s tests`

```text
Ran 30 tests in ~20s
OK
```

Coverage: doctor evaluation on injected facts (READY, missing KVM,
not-writable KVM, old kernel/glibc, low RAM/disk, vx warning, version
parsing), plan generation with exact documented commands, guardrails
(max/min forks, timeout cap, duplicate names, bad slug/command/regex),
ID parsing for all four prefixes, score extraction, winner ranking
(highest score, faster tiebreak, all-fail → no winner), full shim race
end-to-end, cleanup on mid-race failure, capture failure report,
pending-cleanup recording, demo labelling, `run` refusing without `--yes`,
deterministic shim IDs.

## 5. Web demo — SIMULATION

`web/index.html` (single file, no build): pick 2–6 strategies, RACE button,
fork animation, progress bars, crash handling, winner stamp, results table,
share-card PNG download (canvas), interactive doctor checklist preset to
this VM's real NOT-READY state, reduced-motion support, mobile-first.
Verified: JS syntax-checked (`node --check`), rendered screenshots at
1280px and 412px in `assets/preview-desktop.png` /
`assets/preview-mobile.png`, viewed and fixed (headline overlap, badge
overflow).

## 6. Assets & video

- `assets/logo.png` — 1024×1024 glossy gold-coin emblem (fork → 3 lanes,
  winner star, checkered arc), PIL-generated, viewed.
- `assets/thumbnail.png` — 1280×720, viewed, text-overflow fixed.
- `demo.mp4` — 52s, 1280×720, PIL frames + ffmpeg; scenes labelled
  SIMULATION/SHIM; duration verified with ffprobe; frame extracted and viewed.

## 7. What is NOT proven (UNCHECKED)

| Item | Why | What's needed |
|---|---|---|
| Live Virtax race | Build VM has no `/dev/kvm`, no `vx` binary | READY host (bare-metal/nested-virt, kernel ≥ 6.17, glibc ≥ 2.34) + real `vx`, then `./forkrace.py run --strategies s.json --yes` |
| Real `vx` stdout format | Only documented command shapes were provided | ID parsing is prefix-based and tolerant of extra text, but confirm against real output on first live run |
| Loser deletion on live Virtax | No delete command in the documented set | Operator removal via `pending_cleanup` IDs, or supply `--cleanup-cmd` once the real delete shape is known |
| Parallel exec | Engine execs forks sequentially | Strategies are independent; parallelizing exec is a safe future optimization once live timings are known |

## 8. LIVE Virtax race — PROVEN 2026-12-30 (GitHub Actions, free)

Route: GitHub-hosted `ubuntu-26.04` runner exposes `/dev/kvm` (svm flag,
kernel 7.0.0-1024-azure, 15.6 GiB RAM, 85.9 GiB free). Workflow
`.github/workflows/live-kvm.yml` + `scripts/live-race.sh`: chmod /dev/kvm,
doctor READY, install vx + virtax-install (official installers), single-node
cluster over SSH-to-self, busybox base machine, ForkRace live race.

Green run: https://github.com/agungvg/forkrace-virtax/actions/runs/52760498655
- Virtax 0.1.27 up: ctl-0 / worker-0 / ingress-0 alive
- base mch_f8129cdfb82d914737bf, point pnt_b968360d628222da9fbf, point disk dsk_bbf36ca194e130dc9db6
- cautious mch_a9c965cf787289c4f204 exit 0 score 41 (2.024s)
- balanced mch_7e829814b9cfc44ed3a5 exit 0 score 67 (1.026s) WINNER
- aggressive mch_a6ae3ef1e347f18459df exit 3 score 99 correctly loses
- artifact forkrace-live-proof: doctor/nodes/race logs + race-report.live.json

Bugs found+fixed by live runs: fork must copy the POINT's disk (not base
disk); fork exec needs transport retry (instant exit 125 until ready).
