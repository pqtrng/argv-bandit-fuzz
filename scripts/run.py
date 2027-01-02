"""Run AFL++ on tiffinfo for several rounds, with a random option set each round.

Each round starts from <out>/pool and adds the files it found to it.
Needs the seeds and tiffinfo already built (make seeds-docker).
"""

import argparse
import hashlib
import os
import random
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


def build_command(arm: list, secs: int, inp: Path, out: Path) -> list:
    """Return the afl-fuzz command for one round, as a list."""
    return [
        "afl-fuzz",
        "-V",
        str(secs),
        "-t",
        "100+",  # skip pool files that are too slow for this arm; 100ms at most
        "-i",
        str(inp),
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
    if out.exists():
        die(f"{out} already exists: pick a new --out")


def make_pool(run_dir: Path) -> Path:
    """Create run_dir/pool with the seeds; write their hashes. Return the pool."""
    pool = run_dir / "pool"
    pool.mkdir(parents=True)
    for p in sorted(SEEDS.glob("*.tif")):
        shutil.copy(p, pool / p.name)
    (run_dir / "seeds.sha256").write_text("\n".join(seed_hashes()) + "\n")
    return pool


def add_to_pool(round_dir: Path, pool: Path, n: int) -> int:
    """Copy the files round n found into pool. Return how many."""
    added = 0
    for p in sorted((round_dir / "default" / "queue").glob("id:*")):
        if ",orig:" in p.name:  # came from the pool, not found in this round
            continue
        shutil.copy(p, pool / f"r{n:02d}_{p.name}")
        added += 1
    return added


def run_afl(cmd: list, log: Path) -> float:
    """Run cmd with AFL++'s UI off, output to log. Return wall seconds."""
    # AFL_TMPDIR: AFL++ writes the input file it is about to test before every exec;
    # keep that file off the Mac-mounted /src, where it halves the speed
    # (30 s: 16,935 execs without it, 33,459 with it).
    # AFL_CRASHING_SEEDS_AS_NEW_CRASH: a pool file can be fine for one arm and
    # crash another; save that crash instead of skipping the file.
    env = dict(
        os.environ,
        AFL_NO_UI="1",
        AFL_TMPDIR="/tmp",
        AFL_CRASHING_SEEDS_AS_NEW_CRASH="1",
    )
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


def run_round(run_dir: Path, pool: Path, arm: list, n: int, secs: int) -> None:
    """Fuzz from pool with arm for one round, then add what it found to pool."""
    out = run_dir / f"round_{n:02d}"
    before = len(list(pool.iterdir()))
    wall = run_afl(
        cmd=build_command(arm=arm, secs=secs, inp=pool, out=out), log=log_path(out=out)
    )
    s = read_stats(out=out)
    added = add_to_pool(round_dir=out, pool=pool, n=n)
    print(
        f"round {n:02d} arm: {' '.join(arm) or 'none'} "
        f"pool {before} + {added} wall {wall:.1f} s",
        flush=True,
    )
    print(" " + " ".join(f"{key} {s[key]}" for key in NUMERIC), flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Run AFL++ rounds on tiffinfo, with a random arm each round."
    )
    ap.add_argument("--secs", type=int, default=300, help="round length (afl-fuzz -V)")
    ap.add_argument("--rounds", type=int, default=24, help="number of rounds")
    ap.add_argument("--seed", type=int, required=True, help="seed for the arm order")
    ap.add_argument("--out", type=Path, required=True, help="new run folder")
    args = ap.parse_args()

    if args.secs < 1:
        die(f"--secs must be at least 1, got {args.secs}")
    if args.rounds < 1:
        die(f"--rounds must be at least 1, got {args.rounds}")

    arms = read_arms(OPTIONS_FILE)
    check_inputs(args.out)

    pool = make_pool(run_dir=args.out)
    print(f"seed {args.seed} rounds {args.rounds} secs {args.secs}", flush=True)
    rng = random.Random(args.seed)  # once, before the loop
    for n in range(1, args.rounds + 1):
        run_round(
            run_dir=args.out, pool=pool, arm=rng.choice(arms), n=n, secs=args.secs
        )


if __name__ == "__main__":
    main()
