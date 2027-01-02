AFL_IMAGE := aflplusplus/aflplusplus@sha256:4616a24e6e6d78ee6610c1b05f8719536925e246df0f3a112e0f405e3b97c825
DOCKER    := docker run --rm -v "$(CURDIR)":/src -w /src $(AFL_IMAGE)
TIFF_VER := 3.9.7
TIFF_DIR := tiff-$(TIFF_VER)
TIFF_TGZ := $(TIFF_DIR).tar.gz
TIFF_URL := https://download.osgeo.org/libtiff/$(TIFF_TGZ)
TIFF_SHA256 := f5d64dd4ce61c55f5e9f6dc3920fbe5a41e02c2e607da7117a35eb5c320cef6a
TIFF_CONF_FLAGS := --disable-shared --enable-zlib --enable-pixarlog \
                   --disable-jpeg --disable-old-jpeg --disable-jbig --disable-cxx
TIFF_TOOLS := third_party/$(TIFF_DIR)/tools
TIFFINFO := $(TIFF_TOOLS)/tiffinfo
SECS ?= 300
OUT  ?= results/runs/try
ROUNDS ?= 24

.PHONY: shell build smoke seeds-docker screen-docker hooks tiff-src tiff-configure tiffinfo seeds screen check options options-check options-docker options-check-docker run run-docker

shell:
	docker run -it --rm -v "$(CURDIR)":/src -w /src $(AFL_IMAGE) bash

tiff-src:
	command -v afl-clang-fast >/dev/null || \
	{ echo "Run this inside the AFL++ container: use 'make shell' or 'make build'"; exit 1; }
	mkdir -p third_party && cd third_party && \
	{ test -f $(TIFF_TGZ) || wget $(TIFF_URL); } && \
	echo "$(TIFF_SHA256)  $(TIFF_TGZ)" | sha256sum -c - && \
	{ test -d $(TIFF_DIR) || tar xzf $(TIFF_TGZ); }

tiff-configure: tiff-src
	cp /usr/share/misc/config.guess /usr/share/misc/config.sub third_party/$(TIFF_DIR)/config/
	cd third_party/$(TIFF_DIR) && CC=afl-clang-fast ./configure $(TIFF_CONF_FLAGS)

tiffinfo: tiff-configure
	AFL_USE_ASAN=1 $(MAKE) -C third_party/$(TIFF_DIR) -j"$$(nproc)"

seeds: tiffinfo
	TIFF_TOOLS=$(TIFF_TOOLS) bash scripts/make_seeds.sh

run:
	python3 scripts/run.py --secs $(SECS) --rounds $(ROUNDS) --seed $(SEED) --out $(OUT)

screen: seeds
	TIFFINFO=$(TIFFINFO) bash scripts/screen.sh

check: seeds
	file $(TIFFINFO)
	$(TIFFINFO) seeds/bw_g4.tif
	afl-showmap -q -o showmap.txt -- $(TIFFINFO) seeds/bw_g4.tif
	wc -l showmap.txt

build:
	$(DOCKER) make tiffinfo

smoke:
	$(DOCKER) make check

seeds-docker:
	$(DOCKER) make seeds

screen-docker:
	$(DOCKER) make screen

run-docker:
	$(DOCKER) make run SECS=$(SECS) ROUNDS=$(ROUNDS) SEED=$(SEED) OUT=$(OUT)

hooks:
	pre-commit install

options: screen
	python3 scripts/pick_options.py

options-check: screen
	python3 scripts/pick_options.py --check

options-docker:
	$(DOCKER) make options

options-check-docker:
	$(DOCKER) make options-check
