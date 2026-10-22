#!/usr/bin/env python3
"""Load and merge the pr-lifecycle config (user file, then the optional repo file) and print it as JSON.

Usage:
  load-config.py USER_YML REPO_YML                 print the merged config as JSON
  load-config.py --auto-ready USER_YML REPO_YML    print `true` or `false`: may Finalization run `gh pr ready`?

Repo keys override user keys one by one (shallow merge), except:
  - user-only keys (artifacts_*, jira_*, slack_*, cursor_*, model_prices) and removed keys (qa_deploy_cmd,
    qa_smoke_tests) are ignored in the repo file, with a warning;
  - auto_ready fails closed. Only a real boolean `true` counts as true. `false`, a quoted "false", 0, an empty
    value or any other non-boolean in either file resolves to false (non-booleans warn). The key missing from
    both files means the default, true. The merged JSON always carries auto_ready as a boolean.

A missing repo file is normal. A missing or unreadable user file, malformed YAML, a non-string key or missing
PyYAML exits non-zero with a message on stderr and nothing on stdout, so `--auto-ready` never prints `true` on a
failure.
Warnings go to stderr.
"""
import json, os, re, sys

IGNORED_IN_REPO = re.compile(r'(artifacts|jira|slack|cursor)_|(model_prices|qa_deploy_cmd|qa_smoke_tests)$')


def layer_auto_ready(layer, path, warn):
    """One file's say on auto_ready: True, False, or None when the file doesn't set it."""
    if "auto_ready" not in layer:
        return None
    v = layer["auto_ready"]
    if v is True or v is False:
        return v
    warn("warning: auto_ready in %s is %r, not true or false; treating it as false (the PR stays a draft)" % (path, v))
    return False


def merge(user, repo, user_path, repo_path, warn):
    cfg = dict(user)
    if repo is not None:
        ignored = [k for k in repo if IGNORED_IN_REPO.match(k)]
        if ignored:
            warn("warning: ignoring user-only or removed keys in %s: %s" % (repo_path, ", ".join(ignored)))
        cfg.update({k: v for k, v in repo.items() if k not in ignored})
    u = layer_auto_ready(user, user_path, warn)
    r = layer_auto_ready(repo or {}, repo_path, warn)
    if u is False and r is True:
        warn("note: auto_ready: true in %s is overridden by your user config; pr-lifecycle won't undraft the PR" % repo_path)
    elif r is False and u is True:
        warn("note: auto_ready: false in %s overrides your user config; pr-lifecycle won't undraft the PR" % repo_path)
    cfg["auto_ready"] = u is not False and r is not False  # false in either layer wins; unset in both = true
    return cfg


def read_yaml(path, yaml):
    with open(path) as f:
        data = yaml.safe_load(f)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("%s must be a YAML mapping, got %s" % (path, type(data).__name__))
    bad = [k for k in data if not isinstance(k, str)]
    if bad:
        raise ValueError("%s: config keys must be strings, got %s" % (path, ", ".join(repr(k) for k in bad)))
    return data


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    auto_ready_only = argv[:1] == ["--auto-ready"]
    paths = argv[1:] if auto_ready_only else argv
    if len(paths) != 2:
        sys.exit("usage: load-config.py [--auto-ready] USER_YML REPO_YML")
    user_path, repo_path = paths
    try:
        import yaml  # PyYAML is not in the Python standard library
    except ImportError:
        sys.exit("pr-lifecycle needs PyYAML: run `python3 -m pip install --user pyyaml`, then re-run pr-lifecycle.")
    try:
        user = read_yaml(user_path, yaml)
        repo = read_yaml(repo_path, yaml) if os.path.exists(repo_path) else None
    except (OSError, ValueError, yaml.YAMLError) as e:
        sys.exit("config load failed: %s" % e)
    cfg = merge(user, repo, user_path, repo_path, lambda m: print(m, file=sys.stderr))
    print(json.dumps(cfg["auto_ready"] if auto_ready_only else cfg))


if __name__ == "__main__":
    main()
