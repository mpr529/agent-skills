# Base ref that plugin versions are compared against; override with `make check-plugin-versions BASE=<ref>`.
BASE ?= origin/master

.PHONY: check-plugin-versions
check-plugin-versions:
	python3 .github/scripts/check_plugin_versions.py --base "$(BASE)"
