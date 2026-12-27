"""Run AFL++ on tiffinfo for one round with one option set.

Writes the seeds' sha256 and AFL++'s output to <out>.log.
Needs the seeds and tiffinfo already built (make seeds-docker).
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

OPTIONS_FILE = Path("option_sets.txt")
N_ARMS = 5

SEEDS = Path("seeds")
N_SEEDS = 13  # created by scripts/make_seeds.sh
TIFFINFO = Path("third_party/tiff-3.9.7/tools/tiffinfo")
NUMERIC = (
    "execs_done",
    "edges_found",
    "saved_crashes",
    "calibration_time",
    "fuzz_time",
    "exec_timeout",
)


def seed_hashes() -> list:
    lines = []
    for p in sorted(SEEDS.glob("*.tif")):
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{h}  {p.name}")
    return lines


def die(msg: str) -> None:
    # sys.exit with a string prints it to stderr and exits with code 1.
    sys.exit(f"run.py: {msg}")


def read_arms(path: Path) -> list:
    """return the arms in path as lists of options; 'none' -> []."""
    arms = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        arms.append([] if line == "none" else line.split())
    if len(arms) != N_ARMS:
        die(f"{path}: expected {N_ARMS} arms, got {len(arms)}")
    return arms


def build_command(arm: list, secs: int, out: Path) -> list:
    """Return the afl-fuzz command for one round, as a list."""
    return [
        "afl-fuzz",
        "-V",
        str(secs),
        "-i",
        str(SEEDS),
        "-o",
        str(out),
        "--",
        str(TIFFINFO),
        *arm,
        "@@",
    ]


def log_path(out: Path) -> Path:
    return out.with_name(out.name + ".log")


def check_inputs(out: Path) -> None:
    """Stop unless everything a round needs is there and out is new."""
    if shutil.which("afl-fuzz") is None:
        die("afl-fuzz not found: run inside the container (make run-docker)")
    if not os.access(TIFFINFO, os.X_OK):
        die(f"missing {TIFFINFO}: run 'make build' first")
    n = len(list(SEEDS.glob("*.tif")))
    if n != N_SEEDS:
        die(
            f"expected {N_SEEDS} seeds in {SEEDS}/, got {n}: run 'make seeds-docker' first"
        )
    for p in (out, log_path(out)):
        if p.exists():
            die(f"{p} already exists: pick a new --out")
    out.parent.mkdir(parents=True, exist_ok=True)


def run_afl(cmd: list, log: Path) -> float:
    """Run cmd with AFL++'s UI off, output to log. Return wall seconds."""
    # AFL_TMPDIR: AFL++ writes the input file it is about to test before every exec;
    # keep that file off the Mac-mounted /src, where it halves the speed
    # (30 s: 16,935 execs without it, 33,459 with it).
    env = dict(os.environ, AFL_NO_UI="1", AFL_TMPDIR="/tmp")
    start = time.monotonic()
    with open(log, "a") as f:
        rc = subprocess.run(
            cmd, stdout=f, stderr=subprocess.STDOUT, env=env, check=False
        ).returncode
    wall = time.monotonic() - start
    if rc != 0:
        die(f"afl-fuzz exited with {rc}: see {log}")
    return wall


def read_stats(out: Path) -> dict:
    """Return fuzzer_stats as a dict; the NUMERIC keys as ints."""
    path = out / "default" / "fuzzer_stats"
    if not path.exists():
        die(f"missing {path}: afl-fuzz exited 0 but wrote no stats")
    stats = {}
    for line in path.read_text().splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            stats[key.strip()] = value.strip()
    for key in NUMERIC:
        if key not in stats:
            die(f"{path}: no key {key}")
        stats[key] = int(stats[key])
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description="Run one AFL++ round on tiffinfo.")
    ap.add_argument("--secs", type=int, default=300, help="round length (afl-fuzz -V)")
    ap.add_argument("--out", type=Path, required=True, help="new AFL++ output folder")
    args = ap.parse_args()

    if args.secs < 1:
        die(f"--secs must be at least 1, got {args.secs}")

    arms = read_arms(OPTIONS_FILE)
    check_inputs(args.out)
    log = log_path(args.out)
    with open(log, "w") as f:
        f.write("# seeds (sha256)\n")
        f.write("\n".join(seed_hashes()) + "\n")
    arm = arms[4]  # fixed in version 1: -d -s -z
    cmd = build_command(arm, args.secs, args.out)
    wall = run_afl(cmd, log)
    s = read_stats(args.out)

    print(f"arm: {' '.join(arm) or 'none'}  wall: {wall:.1f} s (asked {args.secs})")
    print(
        f"execs_done {s['execs_done']}  edges_found {s['edges_found']}  "
        f"saved_crashes {s['saved_crashes']}"
    )
    print(
        f"calibration_time {s['calibration_time']}  fuzz_time {s['fuzz_time']}  "
        f"exec_timeout {s['exec_timeout']}"
    )


if __name__ == "__main__":
    main()
