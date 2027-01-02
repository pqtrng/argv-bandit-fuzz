# argv-bandit-fuzz

## What

An experiment in choosing which command-line options to pass to `tiffinfo` while
fuzzing it with AFL++. It will compare picking an option set uniformly at random
against picking one with Thompson sampling, a multi-armed bandit method.

## Status

Why the experiment is set up this way: [DESIGN.md](DESIGN.md).

- [x] Build `tiffinfo` with AFL++ and ASan in a pinned container
- [x] Reproducible seeds, coverage screening, choice of the 5 arms ([DESIGN.md](DESIGN.md))
- [ ] Runner and random strategy
- [ ] Pilot run: restart cost, share of rounds with new edges
- [ ] Thompson sampling strategy
- [ ] Analysis plan in DESIGN.md, written before the main runs
- [ ] Main runs: 2 strategies × 5 runs × 2 h
- [ ] Crash triage and analysis; results in this README

## Requirements

- Docker. Nothing else needs to be installed on the host.
- AFL++ 5.04a, pinned by digest:
  `aflplusplus/aflplusplus@sha256:4616a24e6e6d78ee6610c1b05f8719536925e246df0f3a112e0f405e3b97c825`
- Tested on an aarch64 (ARM64) Docker host.

## Build & run

```sh
make build          # download, verify, configure and build libtiff + tiffinfo in a container
make seeds-docker   # build, then create the 13 seed TIFFs in seeds/ and print their sha256
make screen-docker  # build, create the seeds, then measure the afl-showmap coverage of
                    # all 768 option sets into results/screen/ (not committed)
make options-docker # build, create the seeds, screen, then pick the 4 option sets
                    # and write option_sets.txt (committed)
make options-check-docker  # same, but compare with the committed option_sets.txt
                    # instead of writing it; fails if they differ
make smoke          # build, create the seeds, then run tiffinfo on seeds/bw_g4.tif
                    # and measure coverage with afl-showmap
make shell          # open an interactive shell in the same container
make hooks          # install the pre-commit format check (once per clone, on the host)
make run-docker     # AFL++ rounds on tiffinfo with a random option set each round;
                    # SEED= is required (also SECS=, ROUNDS=, OUT=);
                    # does not build or create seeds: run make seeds-docker first
```

The other targets (`tiff-src`, `tiff-configure`, `tiffinfo`, `seeds`, `screen`,
`options`, `options-check`, `check`) run only inside the container. Call them
through the `-docker` targets above or `make build` / `make smoke`; run directly on
the host, they stop with an error.

## Option sets

`option_sets.txt` lists the bandit's 5 arms, one per line: `none` (the baseline)
and the 4 option sets picked by `scripts/pick_options.py`. Do not edit it by hand:
`make options-check-docker` recomputes it and fails if it differs. How and why
they are picked: [DESIGN.md](DESIGN.md#5-option-sets).

## Target

- libtiff 3.9.7, fuzzed through the `tiffinfo` program.
- libtiff is built as a static library (`--disable-shared`) and linked into
  `tiffinfo`, so the fuzzed program is a real executable, not a libtool wrapper
  script. System libraries such as libc and zlib are still linked dynamically.
- Compiled with `afl-clang-fast` (AFL++ coverage instrumentation) and
  AddressSanitizer (`AFL_USE_ASAN=1`).
- Codecs: zlib and PixarLog enabled; JPEG, old-JPEG, JBIG and C++ support disabled.

## Source integrity

The tarball comes from `download.osgeo.org/libtiff/`. Its SHA-256 was recorded on
first download (2026-12-08) and is pinned in the `Makefile` (`TIFF_SHA256`);
`make build` re-checks it before extracting. The hash has not been cross-checked
against an independent source.

## Limitations

1. No JPEG support is built, so libtiff's JPEG code paths are not fuzzed.
2. The 2007 `config.guess` / `config.sub` shipped with libtiff 3.9.7 do not
   recognise aarch64. The build copies the 2022 versions from the AFL++ image over
   them, so the extracted upstream source is modified.
3. `afl-showmap` edge counts are only comparable between runs of the same build.
4. `tiffinfo` 3.9.7 exits with status 0 even when it cannot open the input file,
   so its exit status does not show whether a file was read. `make smoke` therefore
   always recreates `seeds/` first instead of relying on it.
