#!/usr/bin/env python3
"""Render demo.mp4 (<=150s) from PIL frames piped to ffmpeg.

Scenes are labelled honestly: web = SIMULATION, CLI demo = SHIM,
doctor = real checks on the build VM (NOT-READY, no /dev/kvm).
No live Virtax footage is claimed or faked.
"""
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_assets import font, INK, GREEN, AMBER, CREAM, MINT, RED  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1280, 720, 24
MUTED = (92, 96, 85, 255)
WHITE = (255, 255, 255, 255)


def base():
    img = Image.new("RGB", (W, H), CREAM[:3])
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(0, W, 34):
        d.line([x, 0, x, H], fill=(21, 23, 18, 16))
    for y in range(0, H, 34):
        d.line([0, y, W, y], fill=(21, 23, 18, 16))
    for i in range(0, W, 36):
        d.rectangle([i, 0, i + 36, 18], fill=INK if (i // 36) % 2 == 0 else WHITE)
        d.rectangle([i, 18, i + 36, 36], fill=WHITE if (i // 36) % 2 == 0 else INK)
    d.line([0, 36, W, 36], fill=INK, width=3)
    return img, d


def badge(d, text, x=48, y=648):
    w = d.textlength(text, font=font(26)) + 44
    d.rounded_rectangle([x, y, x + w, y + 46], radius=23, fill=RED, outline=INK, width=3)
    d.text((x + 22, y + 8), text, font=font(26), fill=WHITE)


def title_scene(t):
    img, d = base()
    logo = Image.open(ROOT / "assets" / "logo.png").resize((430, 430), Image.LANCZOS)
    img.paste(logo, (64, 160), logo)
    d.text((560, 130), "VIRTAX · MACHINE / DISK / POINT", font=font(27), fill=GREEN)
    d.text((556, 172), "ForkRace", font=font(112), fill=INK)
    d.rectangle([560, 304, 1216, 366], fill=AMBER, outline=INK, width=3)
    d.text((580, 316), "Stop guessing. Race the forks.", font=font(36), fill=INK)
    d.text((560, 404), "Capture one point, fork N machines,", font=font(34, bold=False), fill=INK)
    d.text((560, 452), "race strategies, keep the winner.", font=font(34, bold=False), fill=INK)
    badge(d, "WEB = SIMULATION · DEMO = SHIM", 560, 540)
    return img


def flow_scene(t):
    img, d = base()
    d.text((48, 70), "The problem: tuning by vibes", font=font(54), fill=INK)
    d.text((48, 146), "Every config test starts from a different machine state,",
           font=font(32, bold=False), fill=MUTED)
    d.text((48, 192), "so nobody knows which change actually won.",
           font=font(32, bold=False), fill=MUTED)
    steps = ["vx machine capture → pnt_", "vx disk copy → dsk_",
             "vx machine create → mch_ ×N", "vx machine exec → score",
             "keep winner · cleanup losers"]
    y = 282
    for i, s in enumerate(steps):
        if t < i * 0.16:
            break
        d.rounded_rectangle([48, y, 860, y + 58], radius=29,
                            fill=MINT if i % 2 == 0 else WHITE, outline=INK, width=3)
        d.text((78, y + 12), s, font=font(30), fill=INK)
        y += 74
    d.text((900, 320), "Same point.", font=font(44), fill=GREEN)
    d.text((900, 380), "Same start.", font=font(44), fill=GREEN)
    d.text((900, 440), "Real winner.", font=font(44), fill=INK)
    return img


def doctor_scene(t):
    img, d = base()
    d.text((48, 70), "doctor: real host checks", font=font(54), fill=INK)
    d.text((48, 146), "Build VM for this project — measured, not assumed:",
           font=font(32, bold=False), fill=MUTED)
    rows = [("kernel ≥ 6.17", "7.0.0", True), ("/dev/kvm present + writable", "missing", False),
            ("glibc ≥ 2.34", "2.39", True), ("x86_64 + vmx/svm flags", "no vmx/svm", False),
            ("RAM / disk headroom", "7.8 GiB / 43 GiB free", True)]
    y = 226
    for i, (name, detail, ok) in enumerate(rows):
        if t < i * 0.14:
            break
        d.rounded_rectangle([48, y, 1030, y + 62], radius=14, fill=WHITE, outline=INK, width=3)
        d.rounded_rectangle([66, y + 14, 100, y + 48], radius=8,
                            fill=MINT if ok else (246, 207, 199, 255), outline=INK, width=2)
        d.text((74, y + 16), "✓" if ok else "✗", font=font(24), fill=INK)
        d.text((122, y + 14), name, font=font(30), fill=INK)
        d.text((700, y + 16), detail, font=font(28), fill=MUTED)
        y += 76
    if t > 0.72:
        d.text((48, 622), "Verdict: NOT-READY — so no live cluster was faked.",
               font=font(36), fill=RED)
    return img


RACERS = [("cautious", 41, 0), ("balanced", 67, 0), ("aggressive", 58, 0), ("broken", 99, 3)]


def race_scene(t):
    img, d = base()
    d.text((48, 70), "demo: the shim race", font=font(54), fill=INK)
    d.text((48, 146), "fake-vx shim · capture pnt_000001 · fork 4 · exec · score",
           font=font(30, bold=False), fill=MUTED)
    y = 222
    for i, (name, score, exit_code) in enumerate(RACERS):
        local = max(0.0, min(1.0, (t - i * 0.05) / 0.62))
        ease = 1 - (1 - local) ** 2
        if exit_code:
            ease = min(ease, 0.72)
        winner = name == "balanced" and t > 0.8
        d.rounded_rectangle([48, y, 1232, y + 92], radius=16,
                            fill=(255, 247, 223, 255) if winner else WHITE,
                            outline=AMBER if winner else INK, width=5 if winner else 3)
        d.text((76, y + 12), ("★ " if winner else "") + name, font=font(34), fill=INK)
        status = ""
        if local >= 1 or (exit_code and ease >= 0.72 and t > 0.55):
            status = f"exit {exit_code} · score {score}" + (" (void)" if exit_code else "")
            if winner:
                status += " · WINNER — kept"
        d.text((1204 - d.textlength(status, font=font(28)), y + 16), status, font=font(28),
               fill=RED if exit_code and status else GREEN)
        d.rounded_rectangle([76, y + 56, 1204, y + 78], radius=11, fill=CREAM, outline=INK, width=2)
        fill_w = int((1204 - 76 - 4) * ease)
        if fill_w > 4:
            col = RED if exit_code else (AMBER if winner else GREEN)
            d.rounded_rectangle([78, y + 58, 78 + fill_w, y + 76], radius=9, fill=col)
        y += 104
    badge(d, "SHIM — NOT A LIVE VIRTAX RESULT")
    return img


def guard_scene(t):
    img, d = base()
    d.text((48, 70), "Guardrails, not vibes", font=font(54), fill=INK)
    items = ["max 8 forks per race", "timeout cap 600s per strategy",
             "run refuses without --yes", "winner must exit 0 — a crashed 99 loses",
             "losers recorded in race-report.json", "no invented vx commands"]
    y = 180
    for i, s in enumerate(items):
        if t < i * 0.13:
            break
        d.text((64, y), "✓", font=font(36), fill=GREEN)
        d.text((118, y + 2), s, font=font(36, bold=False), fill=INK)
        y += 68
    d.text((48, 620), "30 unit tests · doctor / plan / scoring / shim race / cleanup",
           font=font(30), fill=MUTED)
    return img


def end_scene(t):
    img, d = base()
    logo = Image.open(ROOT / "assets" / "logo.png").resize((360, 360), Image.LANCZOS)
    img.paste(logo, (80, 190), logo)
    d.text((500, 150), "ForkRace", font=font(96), fill=INK)
    lines = ["./forkrace.py doctor", "./forkrace.py plan --strategies s.json",
             "./forkrace.py demo        # shim", "./forkrace.py run --yes   # real vx"]
    y = 300
    for line in lines:
        d.text((500, y), line, font=font(32), fill=INK)
        y += 54
    d.text((500, 540), "On a READY host, the same engine races real machines.",
           font=font(30, bold=False), fill=GREEN)
    badge(d, "SIMULATION + SHIM LABELLED · LIVE NEEDS KVM HOST", 500, 606)
    return img


SCENES = [(title_scene, 6), (flow_scene, 9), (doctor_scene, 9),
          (race_scene, 12), (guard_scene, 8), (end_scene, 8)]


def main():
    total = sum(s for _, s in SCENES)
    out = ROOT / "demo.mp4"
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-shortest", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    frames = 0
    for scene, seconds in SCENES:
        for f in range(seconds * FPS):
            img = scene(f / (seconds * FPS))
            proc.stdin.write(img.tobytes())
            frames += 1
    proc.stdin.close()
    proc.wait()
    print(f"wrote {out} · {frames} frames · {total}s at {FPS}fps · rc={proc.returncode}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
