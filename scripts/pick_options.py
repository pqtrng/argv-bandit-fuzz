"""Part C: pick the tiffinfo option sets for the bandit.

Read the screening results of part B (results/screen/), subtract the
edges that come only from parsing argv, pick the best N_SETS option
sets by coverage, and write option_sets.txt. With --check, recompute
and compare with the committed file instead of writing it.
"""

import argparse
import difflib
import math
import sys
from itertools import combinations
from pathlib import Path

# The bandit has 5 arms: these N_SETS picked sets plus the no-option baseline.
N_SETS = 4

# Where scripts/screen.sh (part B) writes its results.
SCREEN_DIR = Path("results/screen")

# 2**8 combinations of the 8 boolean flags x 3 values of -f
# (none, lsb2msb, msb2lsb); see FLAGS and FILLS in scripts/screen.sh.
N_CONFIGS = 768
# Arms with more flags are hard to explain; 3 is the most a set may use.
MAX_FLAGS = 3

# The committed output: one arm per line, read by the bandit.
OUT_FILE = Path("option_sets.txt")


def die(msg):
    # sys.exit with a string prints it to stderr and exits with code 1.
    sys.exit(f"pick_options.py: {msg}")


def read_one(path):
    """Return (header, edges) of one screening file.

    header is the first line without '#', e.g. "" or "-D -f lsb2msb".
    edges is the set of edge IDs on the other lines.
    """
    if not path.exists():
        die(f"missing {path}: run 'make screen-docker' first")
    lines = path.read_text().splitlines()
    if not lines or not lines[0].startswith("#"):
        die(f"{path}: first line must start with '#'")
    header = lines[0][1:]
    edges = set(lines[1:])
    for e in edges:
        if not e.isdigit():
            die(f"{path}: bad edge line {e!r}")
    return header, edges


def load():
    """Read all N_CONFIGS pairs. Return lists opts, c, p indexed by i."""
    for d in ("c", "p"):
        n = len(list((SCREEN_DIR / d).glob("*.txt")))
        if n != N_CONFIGS:
            die(
                f"expected {N_CONFIGS} files in {SCREEN_DIR / d}, got {n}: "
                "run 'make screen-docker' first"
            )

    opts, c, p = [], [], []
    # Loop by number, not over glob(): glob order is not numeric.
    for i in range(N_CONFIGS):
        hc, ec = read_one(SCREEN_DIR / "c" / f"{i}.txt")
        hp, ep = read_one(SCREEN_DIR / "p" / f"{i}.txt")
        if hc != hp:
            die(f"option set {i}: c header {hc!r} != p header {hp!r}")
        opts.append(hc)
        c.append(ec)
        p.append(ep)

    # Option set 0 is the baseline (no options); later steps rely on it.
    if opts[0] != "":
        die(f"option set 0 must have no options, got {opts[0]!r}")
    return opts, c, p


def subtract(c, p):
    """Edges each option set reaches on real files, minus the edges it
    reaches on a missing file (argv parsing and the open-failure path)."""
    return [ci - pi for ci, pi in zip(c, p)]


def n_flags(opt):
    """Number of flags in an option string; '-f lsb2msb' counts as 1."""
    tokens = opt.split()
    return len(tokens) - tokens.count("-f")


def group(net):
    """Map each distinct edge set to the option sets i that reach it."""
    groups = {}
    for i, edges in enumerate(net):
        groups.setdefault(frozenset(edges), []).append(i)
    return groups


def representative(ids, opts):
    """The simplest option set of a group: fewest flags, then first
    in string order."""
    return min(ids, key=lambda i: (n_flags(opts[i]), opts[i]))


def candidates(groups, opts, base):
    """Representatives with 1..MAX_FLAGS flags that reach an edge the
    baseline does not, sorted by (flags, string)."""
    cand = []
    for edges, ids in groups.items():
        r = representative(ids, opts)
        if 1 <= n_flags(opts[r]) <= MAX_FLAGS and edges - base:
            cand.append(r)
    return sorted(cand, key=lambda i: (n_flags(opts[i]), opts[i]))


def masks(cand, net, base):
    """Turn each candidate's edges outside the baseline into an int,
    one bit per edge, so union is | and size is bit_count()."""
    extra = sorted(set().union(*(net[i] for i in cand)) - base)
    bit = {e: k for k, e in enumerate(extra)}
    out = {}
    for i in cand:
        m = 0
        for e in net[i] - base:
            m |= 1 << bit[e]
        out[i] = m
    return out


def best_combos(cand, mask):
    """Try every choice of N_SETS candidates. Return the best score and
    all choices that reach it."""
    best, tied = -1, []
    for combo in combinations(cand, N_SETS):
        m = 0
        for i in combo:
            m |= mask[i]
        score = m.bit_count()
        if score > best:
            best, tied = score, [combo]
        elif score == best:
            tied.append(combo)
    return best, tied


def tie_key(combo, opts):
    """Order tied choices: fewest flags in total, then the sorted option
    strings in string order. Python compares strings by code point, so
    uppercase sorts before lowercase: '-D' < '-c' ('D' is 68, 'c' is 99)."""
    names = tuple(sorted(opts[i] for i in combo))
    return (sum(n_flags(s) for s in names), names)


def pick(tied, opts):
    """The tied choice that sorts first under tie_key."""
    return min(tied, key=lambda combo: tie_key(combo, opts))


def run():
    """Steps 1-7: load, subtract, group, filter, search, break ties."""
    opts, c, p = load()
    net = subtract(c, p)
    base = net[0]
    groups = group(net)
    cand = candidates(groups, opts, base)
    if len(cand) < N_SETS:
        die(f"only {len(cand)} candidates, need {N_SETS}")
    # Denominator: edges outside the baseline that ANY of the option
    # sets reaches, not only the candidates.
    extra = set().union(*net) - base
    best, tied = best_combos(cand, masks(cand, net, base))
    return {
        "opts": opts,
        "n_groups": len(groups),
        "n_cand": len(cand),
        "n_combos": math.comb(len(cand), N_SETS),
        "n_base": len(base),
        "n_extra": len(extra),
        "best": best,
        "tied": tied,
        "chosen": pick(tied, opts),
    }


def summary_lines(s):
    pct = f"{100 * s['best'] / s['n_extra']:.1f}%"
    return [
        (
            f"option sets {N_CONFIGS} -> groups {s['n_groups']} -> "
            f"candidates {s['n_cand']} -> choices of {N_SETS} tried {s['n_combos']}"
        ),
        f"baseline edges {s['n_base']}; edges outside baseline {s['n_extra']}",
        (
            f"picked {N_SETS} sets cover {s['best']}/{s['n_extra']} ({pct}) "
            "of the edges outside baseline"
        ),
    ]


def tie_reason(s):
    keys = [tie_key(combo, s["opts"]) for combo in s["tied"]]
    if len(keys) == 1:
        return "no tie"
    fewest = min(k[0] for k in keys)
    if sum(k[0] == fewest for k in keys) == 1:
        return f"fewest flags in total ({fewest})"
    return (
        f"tied on fewest flags ({fewest}); first in string order "
        "(uppercase before lowercase)"
    )


def render(s):
    _, names = tie_key(s["chosen"], s["opts"])
    lines = [
        "# Bandit arms, generated by scripts/pick_options.py: do not edit.",
        "# Regenerate: make options-docker; verify: make options-check-docker.",
        *(f"# {line}" for line in summary_lines(s)),
        "none",
        *names,
    ]
    return "\n".join(lines) + "\n"


def report(s):
    lines = summary_lines(s)
    lines.append(f"{len(s['tied'])} tied choices:")
    for combo in s["tied"]:
        flags, names = tie_key(combo, s["opts"])
        mark = "  <- chosen" if combo == s["chosen"] else ""
        lines.append(f"  {flags} flags: {', '.join(names)}{mark}")
    lines.append(f"reason: {tie_reason(s)}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Pick the bandit's option sets.")
    ap.add_argument(
        "--check",
        action="store_true",
        help=f"recompute and compare with {OUT_FILE}; exit 1 if it differs",
    )
    args = ap.parse_args()

    s = run()
    print(report(s))
    text = render(s)

    if not args.check:
        OUT_FILE.write_text(text)
        print(f"wrote {OUT_FILE}")
        return
    if not OUT_FILE.exists():
        die(f"{OUT_FILE} is missing: run 'make options-docker'")
    old = OUT_FILE.read_text()
    if old != text:
        # Show what differs, so the error says more than "stale".
        sys.stdout.writelines(
            difflib.unified_diff(
                old.splitlines(keepends=True),
                text.splitlines(keepends=True),
                f"{OUT_FILE} (committed)",
                f"{OUT_FILE} (recomputed)",
            )
        )
        sys.stdout.flush()
        die(f"{OUT_FILE} differs from the recomputed result: run 'make options-docker'")
    print(f"{OUT_FILE} is up to date")


if __name__ == "__main__":
    main()
