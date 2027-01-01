# ForkRace — demo script (≤ 3 minutes)

Target: ~2:30 spoken. The bundled `demo.mp4` is a 48s live-proof cut
(timing tower, point ID, exit-3 void); this script is for a longer narrated
recording. Labels stay honest: web = SIMULATION, CLI demo = SHIM,
30 Dec race = LIVE.

## 0:00–0:20 — Hook (thumbnail / logo on screen)

> "Stop guessing. Race the forks. ForkRace captures one Virtax machine point,
> forks it into identical machines, races your strategies from the same
> starting state, and keeps the winner."

## 0:20–0:45 — The problem + the idea (flow diagram)

> "Tuning today is vibes: change a flag, restart, eyeball a graph. Every test
> starts from a different state. Virtax points fix the starting line —
> `machine capture` once, `disk copy` and `machine create --point` per fork,
> `machine exec` to run each strategy, then score. Same point, same start,
> real winner."

## 0:45–1:10 — Doctor tells the truth (terminal)

```bash
./forkrace.py doctor
```

> "First, can this host even be a Virtax worker? Kernel 7.0 passes, glibc
> passes — but there's no /dev/kvm on this VM, so doctor says NOT-READY and
> tells me exactly why. No fake cluster. On a bare-metal worker this goes
> green."

## 1:10–1:35 — Plan before you fork (terminal)

```bash
./forkrace.py plan --strategies examples/strategies.example.json
```

> "Plan is a dry run: the exact documented vx commands, capture once, wait,
> network, fork, exec, score, cleanup. Guardrails printed up front — max 8
> forks, 600-second timeout cap."

## 1:35–2:05 — The shim race (terminal)

```bash
./forkrace.py demo
```

> "Demo runs the real engine against a bundled fake-vx shim — labelled SHIM
> on every line. Four forks from one point. Cautious 41, balanced 67,
> aggressive 58 — and broken scores 99 but crashes with exit 3, so it
> correctly loses. Balanced is kept, losers are cleaned up, and
> race-report.json records everything."

## 2:05–2:25 — Playable simulation (browser, phone width)

> "The web demo is a simulation you can play: pick strategies, hit RACE,
> watch the forks split, download the share card. The doctor checklist even
> starts set to this VM's real NOT-READY state."

## 2:25–2:40 — Close (logo + commands)

> "Stdlib-only Python, 30 passing tests, zero invented vx commands. On a
> READY host it's one command: `forkrace.py run --yes`. ForkRace — stop
> guessing, race the forks."

## Recording checklist

- [ ] Terminal font large; run `doctor`, `plan`, `demo` fresh (delete
      `race-report.json` + `.fake-vx-state.json` first for clean IDs)
- [ ] Browser at phone width for the simulation scene; actually click RACE
- [ ] Keep SIMULATION / SHIM labels visible; never call shim numbers "live"
- [ ] Total ≤ 3:00; export MP4; thumbnail = `assets/thumbnail.png`
