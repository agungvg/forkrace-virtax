# ForkRace — pitch

**One line:** Capture one Virtax machine point, fork it N ways, race your
strategies from an identical starting state, keep the winner.

## The problem

Every team tunes by vibes. Change a flag, restart, eyeball a graph, argue in
the thread. The tests never start from the same machine state, so the
"winner" is whoever argued last — not whichever config actually performed.
Benchmarks drift, caches are warm for one run and cold for the next, and a
crashed experiment with a great partial score still gets quoted.

## The insight

Virtax points make the starting line identical. `machine capture` freezes a
state; `disk copy` + `machine create --point` forks it as many times as you
need. That turns tuning from sequential guessing into a parallel race with a
fair start — the one thing ordinary VMs and containers can't give you
cheaply, because their "identical" clones still diverge in memory and device
state.

## The product

ForkRace is the small engine on top of those primitives:

- **`doctor`** — real host checks (kernel ≥ 6.17, `/dev/kvm`, glibc ≥ 2.34,
  arch, vmx/svm, RAM, disk) with a READY / NOT-READY verdict and remediation
  for every failure. It told us our own build VM is NOT-READY (no
  `/dev/kvm`) — and we believed it instead of faking a cluster.
- **`plan`** — dry-run by default; prints the exact documented `vx` commands
  before anything exists.
- **`run`** — executes via a real `vx` binary, parses `mch_/pnt_/dsk_/net_`
  IDs from stdout, enforces timeouts, scores (exit 0 → extracted score →
  faster), keeps the winner, records losers for cleanup, writes
  `race-report.json`. Refuses without an explicit `--yes`.
- **`demo`** — the same engine against a bundled fake-vx **shim**, labelled
  SHIM in every line, so anyone can verify the full flow in seconds.
- **Web timing tower** — live result up front, then pick strategies and race
  the simulation. Labelled SIMULATION; it teaches the idea in 30 seconds.

Guardrails are the product, not an afterthought: max 8 forks, 600s timeout
cap, winner must exit 0 (our demo's crashed score-99 racer correctly loses to
a clean 67), cleanup on failure, and zero invented `vx` commands.

## Why it wins

1. **It uses the primitives as intended.** Point capture is the hero feature
   of Virtax; ForkRace is a reason to capture points every day, not once.
2. **It's honest.** Simulation says simulation, shim says shim, doctor says
   NOT-READY when it's true. Judges can verify every claim in the repo:
   30 passing tests, a sample race report, measured doctor output.
3. **It's immediately usable.** Stdlib-only Python, one file, no install.
   On a READY host it's `./forkrace.py run --strategies s.json --yes`.
4. **It generalizes.** Config tuning, benchmark races, migration rehearsals,
   agent strategy evaluation — anywhere "try N ways from the same state,
   keep the best" applies.

## Honest limits

- Live race is proven (30 Dec 2026, Virtax 0.1.27 on a KVM runner, point
  `pnt_b968360d628222da9fbf`, balanced 67 kept, aggressive 99 exit 3 loses —
  https://github.com/agungvg/forkrace-virtax/actions/runs/52760498655).
  The build VM itself still lacks `/dev/kvm`, so `doctor` correctly reports
  NOT-READY there; the live run used a READY host, exactly as designed.
- No documented `vx` delete command was provided, so losers are recorded in
  `pending_cleanup` (or removed via an operator-supplied `--cleanup-cmd`)
  rather than deleted through an invented command.

## Ask

It already ran on a READY worker and kept the winner. ForkRace does the
rest — capture, fork, race, score, keep.

*Agung Premana (Lyso) · GitHub @agungvg · Virtax hackathon*
