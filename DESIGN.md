# Design

This file explains why the experiment is set up the way it is. How to build and
run it is in [README.md](README.md).

Items marked _to be measured in the pilot_ are planned checks. The pilot is a
set of short runs before the main experiment. It has not run yet, so these items
have no numbers.

## 1. Question

With the same 5 arms and the same 2 hours, does choosing `tiffinfo`'s
command-line options with Thompson sampling find more than choosing them
uniformly at random?

Scope: 2 strategies × 5 runs × 2 hours, on one target. The results will be
preliminary.

## 2. Setup

- Target: `tiffinfo` from libtiff 3.9.7, built with AddressSanitizer.
- Fuzzer: AFL++, with the Docker image pinned by digest.
- Every run uses the same machine (an aarch64 Mac). Runs from different machines
  are not mixed.

Details are in [README.md](README.md).

## 3. Design decisions

Each decision gives what was chosen, why, and what the pilot will check.

### 3.1 Reward is binary

- **Choice:** a 5-minute round scores 1 if it finds at least one new edge or one
  new crash, and 0 otherwise. The real counts of edges and crashes are still
  recorded. The final measure of the experiment is those counts, not the reward.
- **Why:** Thompson sampling with a 0/1 reward (Beta-Bernoulli) is simple and
  stable. It does not need a scale for "how many edges is a good round".
- **Pilot checks:** see 3.3 (b), and the open question in section 6.

### 3.2 Credit goes to the arm that ran the round

- **Choice:** the reward of a round is credited to the option set that ran in
  that round.
- **Why:** it is the simplest rule, and the round is the only unit the bandit
  controls.
- **Limitation:** all arms share one input pool (3.5). A round can find an edge
  thanks to an input that an earlier arm added, so credit can land on the wrong
  arm.

### 3.3 Rounds of 5 minutes

- **Choice:** 5-minute rounds, so 24 rounds in 2 hours.
- **Why:** short rounds give the bandit more decisions; each round still has to
  be long enough to pay for restarting AFL++ with new options.
- **Pilot checks:**
  - (a) how long a restart takes (_to be measured in the pilot_). If it is
    more than 30 s, the round length changes to 10 minutes.
  - (b) what share of rounds in the second hour still find a new edge (_to be
    measured in the pilot_). If it is below about 20%, the reward is nearly
    always 0 late in the run; this goes into the limitations, or decision 3.1
    is revisited.

### 3.4 Five arms, fixed in advance

- **Choice:** 5 arms: no options, plus the 4 option sets in
  [`option_sets.txt`](option_sets.txt). They are fixed before any fuzzing run,
  are not changed after seeing results, and both strategies use the same 5.
- **Why:** with only 24 rounds, the bandit can learn about at most roughly 4 to 6
  arms. How the 4 sets were picked is in section 5.

### 3.5 One shared pool per run, same seeds for every run

- **Choice:** within a 2-hour run, all arms share one input pool, the folder
  `pool/`. Every run starts it from the same 13 seeds.
- **Why:** so that runs, and the two strategies, can be compared with each other.

### 3.6 A new AFL++ output folder for every round

- **Choice:** each round starts AFL++ from the pool with a new, empty output
  folder. After the round, the files AFL++ added to its queue in that round are
  copied into the pool. Crashing inputs stay in the round's folder. AFL++'s resume
  feature (`AFL_AUTORESUME`) is not used.
- **Why:** the option set can change from one round to the next, so a round is not
  a continuation of the previous one. Separate folders keep the statistics and
  crashes of each round apart, and the reward is given per round.
- **Cost:** every round first re-runs the whole pool, which grows during the run.
  Most of this time counts towards the 5 minutes, but some is added on top;
  3.3 (a) measures it.

- **Limitation:** a pool file that crashes under a later arm is reported again in
  every round where it crashes. New crashes therefore cannot be counted from
  AFL++'s own `saved_crashes`.

## 4. Seeds

13 files, created by `make seeds-docker` (`scripts/make_seeds.sh`), byte-for-byte
reproducible. They were chosen to be:

- small (each under 600 bytes), so AFL++ runs fast;
- varied in image type: palette, grayscale, RGB, black and white;
- varied in compression, covering what this build can read: LZW, ZIP, PackBits,
  CCITT G3 and G4;
- varied in layout: tiles, strips, planar (separate) RGB, big-endian.

Limitations: no PixarLog seed, because `tiffcp` 3.9.7 cannot write one; no JPEG
seed, because JPEG support is disabled in the build.

## 5. Option sets

`tiffinfo` takes 8 boolean flags (`-D -i -c -d -r -s -w -z`) and `-f` with 3
values (none, `lsb2msb`, `msb2lsb`): 2^8 × 3 = 768 option sets. Only 4 of them
can be arms (3.4). `scripts/pick_options.py` picks them from coverage measured
on the seeds. The 3-flag limit and the tie-break were set after a draft
screening on an earlier seed set showed 3 tied choices; on the committed seeds
the same 3 choices tie, and the rule picks the same set.

### Steps

1. **Screen** (`scripts/screen.sh`): for each of the 768 option sets, record the
   `afl-showmap` edges reached on the 13 seeds, and the edges reached on a file
   that does not exist.
2. **Subtract** the second set from the first. What remains is the code an option
   set reaches while reading a TIFF, without argv parsing and the open-failure
   path.
3. **Group** option sets that reach exactly the same edges, and keep the simplest
   one of each group (fewest flags, then first in string order).
4. **Filter:** keep groups whose representative has 1 to 3 flags and reaches at
   least one edge the baseline (no options) does not.
5. **Search** every choice of 4 candidates, and keep the choices that cover the
   most edges outside the baseline.
6. **Break ties:** fewest flags in total, then first in string order (uppercase
   before lowercase).

### Numbers

From the script's report (`make options-docker`) and the header of
`option_sets.txt`:

| Step                                                   | Count             |
| ------------------------------------------------------ | ----------------- |
| Option sets                                            | 768               |
| Groups after subtracting                               | 216               |
| Candidates (1–3 flags, beyond baseline)                | 54                |
| Choices of 4 tried                                     | 316,251           |
| Baseline edges                                         | 474               |
| Edges outside baseline, reached by any of the 768 sets | 399               |
| Covered by the 4 picked sets                           | 393 / 399 (98.5%) |

3 choices tie at 393 edges, all with 12 flags in total. String order picks:

```
-D -c -f lsb2msb
-d -r -f lsb2msb
-d -r -w
-d -s -z
```

### Why subtract argv parsing

Each flag adds a few edges just by being parsed, even if it changes nothing about
how the file is read. Example: `-d` and `-i -d` differ by 1 edge before
subtracting, but reach exactly the same 735 edges after. Without subtracting,
they would count as two different sets and the 1 parsing edge would count as
coverage. Subtracting merges them into one group.

### Why this does not favour one strategy

The coverage screening decides which 5 arms exist. It does not decide how often
each arm is played. Random choice and Thompson sampling use the same 5 arms, so
any advantage of a well-picked arm is available to both.

## 6. Limitations and open questions

- The option sets were picked on the clean seeds, not on mutated inputs. Which
  sets matter may differ once AFL++ has mutated the corpus.
- The limit of 3 flags per set keeps the arms easy to explain. What this limit
  costs has not been measured: sets with more flags were not searched.
- The 3-flag limit and the tie-break were not fixed blind: they were set after
  seeing a draft screening (section 5). They were written into the script
  before the picking was run on the committed seeds.
- **Open question (decision 3.1):** the first time an arm runs, parsing its
  options may show up as a few "new" edges and earn it a reward of 1 it did not
  earn. Whether this happens depends on how the reward is measured (reading
  AFL++'s `fuzzer_stats`, or keeping a separate record with `afl-showmap`). The
  pilot will tell.
- n = 5 runs per strategy, one target: the results will be preliminary.

## 7. Reproduce

```sh
make options-check-docker
```

This rebuilds `tiffinfo`, recreates the seeds, reruns the screening and the
picking, and fails if the result differs from the committed `option_sets.txt`.
