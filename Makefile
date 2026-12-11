AFL_IMAGE := aflplusplus/aflplusplus@sha256:4616a24e6e6d78ee6610c1b05f8719536925e246df0f3a112e0f405e3b97c825
DOCKER    := docker run --rm -v "$(CURDIR)":/src -w /src $(AFL_IMAGE)
TIFF_VER := 3.9.7
TIFF_DIR := tiff-$(TIFF_VER)
TIFF_TGZ := $(TIFF_DIR).tar.gz
TIFF_URL := https://download.osgeo.org/libtiff/$(TIFF_TGZ)
TIFF_SHA256 := f5d64dd4ce61c55f5e9f6dc3920fbe5a41e02c2e607da7117a35eb5c320cef6a
TIFF_CONF_FLAGS := --disable-shared --enable-zlib --enable-pixarlog \
                   --disable-jpeg --disable-old-jpeg --disable-jbig --disable-cxx
TIFFINFO := third_party/$(TIFF_DIR)/tools/tiffinfo

.PHONY: shell build smoke tiff-src tiff-configure tiffinfo check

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

check: tiffinfo
	file $(TIFFINFO)
	$(TIFFINFO) seeds/test.tif
	afl-showmap -q -o showmap.txt -- $(TIFFINFO) seeds/test.tif
	wc -l showmap.txt

build:
	$(DOCKER) make tiffinfo

smoke:
	$(DOCKER) make check
