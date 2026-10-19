# connect-mcp skill: scanner review and check record

This file is a record of the checks run on the connect-mcp skill, not a gate.
The repo has no evidence convention: `docs/` holds only `adr/` and `using-skill-creator.md`, and `CONTRIBUTING.md` defines none.
Nothing in CI reads this file.

Each block shows the command, its literal output, and its exit code.
Long outputs are abbreviated where the block says so.

## CI results on the PR before this change

CI on head 85c8b43a9e1750166398caf20d39c3f60d347e7c (one commit before the extraction; the lockfile and patch are unchanged since):
- Validate Skills job 118142311103: conclusion success. Log lines, abbreviated:
  - Run pnpm install --frozen-lockfile
  - Lockfile is up to date, resolution step is skipped
  - Lockfile passes supply-chain policies (4 entries)
  - Valid skill: ./skills/devex/local-development/connect-mcp
- Package Agent Skills job 118142311747: conclusion success. Log line: Pack verification passed: ...-0.0.42.tgz has 76 files, no development-only paths, and all 4 marketplace skills.
- tests job 118142310817: conclusion success.
- skill-scan job 39276576870 on the same head: fail (blocking findings: 29 before the extraction).

## Commit under test

Command:

````bash
git rev-parse HEAD && git log --oneline master..HEAD
````

Output:

````text
219b90b4e4f823f318f65ea5fe6d9861b1ec711f
219b90b Move connect-mcp selftest out of the skill directory
8472428 Move connect-mcp to engineering/agent-tooling and set owner
85c8b43 Move connect-mcp under the devex domain folder
b9fa30d Allow disable-model-invocation in skills-ref frontmatter
2f1914d Exclude connect-mcp quickstart from the npm package
4161544 Run connect-mcp checks from the repo test loop
c344190 Add connect-mcp onboarding skill
````

Exit code: 0

## Byte-compile the moved and added Python files

Command:

````bash
python3 -m py_compile skills/engineering/agent-tooling/connect-mcp/scripts/connect.py tests/connect-mcp/connect_selftest.py tests/connect-mcp/quickstart_check.py tests/connect-mcp/test_connect_mcp.py && echo compile-ok
````

Output:

````text
compile-ok
````

Exit code: 0

## pyflakes on connect.py and the extracted harness

The three messages are unused local variables in selftest cases that existed before this change. connect.py has none.

Command:

````bash
python3 -m pyflakes skills/engineering/agent-tooling/connect-mcp/scripts/connect.py tests/connect-mcp/connect_selftest.py; rc=$?; echo pyflakes-exit=$rc; exit $rc
````

Output:

````text
tests/connect-mcp/connect_selftest.py:1214:5: local variable 'allowlist' is assigned to but never used
tests/connect-mcp/connect_selftest.py:1215:5: local variable 'jira' is assigned to but never used
tests/connect-mcp/connect_selftest.py:1261:5: local variable 'allowlist' is assigned to but never used
pyflakes-exit=1
````

Exit code: 1

## Repo unittest loop, same command as the CI tests job

Command:

````bash
rc=0; for dir in tests/*/; do python3 -m unittest discover -s "$dir" -v || rc=1; done; exit $rc
````

Output:

````text
test_selftest (test_connect_mcp.ConnectMcp.test_selftest) ... ok
test_selftest_optimized (test_connect_mcp.ConnectMcp.test_selftest_optimized) ... ok
test_validate (test_connect_mcp.ConnectMcp.test_validate) ... ok
test_selftest (test_connect_mcp.QuickstartGate.test_selftest) ... ok

----------------------------------------------------------------------
Ran 4 tests in 1.705s

OK
test_bad_cards_rejected (test_cost.CardChecks.test_bad_cards_rejected) ... ok
test_check_rates_cli_exit_codes (test_cost.CardChecks.test_check_rates_cli_exit_codes) ... ok
test_good_card_ok (test_cost.CardChecks.test_good_card_ok) ... ok
test_build_card_parses_tiers_and_filters (test_cost.FetchPrices.test_build_card_parses_tiers_and_filters) ... ok
test_no_claude_rates_exits (test_cost.FetchPrices.test_no_claude_rates_exits) ... ok
test_slug (test_cost.FetchPrices.test_slug) ... ok
test_bad_entries_skipped (test_cost.ModelPrices.test_bad_entries_skipped) ... model_prices[m] ignored: need numeric input, output, cache_read, cache_write in (0, 1000]
model_prices[m] ignored: need numeric input, output, cache_read, cache_write in (0, 1000]
model_prices[m] ignored: need numeric input, output, cache_read, cache_write in (0, 1000]
ok
test_overlay_overrides_card_and_keeps_others (test_cost.ModelPrices.test_overlay_overrides_card_and_keeps_others) ... ok
test_overlay_prices_unlisted_model (test_cost.ModelPrices.test_overlay_prices_unlisted_model) ... ok
test_longest_prefix_and_cost (test_cost.Pricing.test_longest_prefix_and_cost) ... ok
test_missing_1h_rate_falls_back_to_5m (test_cost.Pricing.test_missing_1h_rate_falls_back_to_5m) ... ok
test_duplicate_stream_lines_counted_once (test_cost.Report.test_duplicate_stream_lines_counted_once) ... ok
test_groups_and_skilldev_footnote (test_cost.Report.test_groups_and_skilldev_footnote) ... ok
test_markdown_has_groups_overhead_and_skilldev_footnote (test_cost.Report.test_markdown_has_groups_overhead_and_skilldev_footnote) ... ok
test_poisoned_card_does_not_inflate_cost (test_cost.Report.test_poisoned_card_does_not_inflate_cost) ... ok
test_skilldev_excluded_from_total (test_cost.Report.test_skilldev_excluded_from_total) ... ok
test_stage_counts_subagents_that_started_in_its_window (test_cost.Report.test_stage_counts_subagents_that_started_in_its_window) ... ok
test_tokens_only_without_usable_prices (test_cost.Report.test_tokens_only_without_usable_prices) ... ok
test_unpriced_model_shows_na_not_misleading_share (test_cost.Report.test_unpriced_model_shows_na_not_misleading_share) ... ok
test_blank_reason_is_never_empty (test_cost.UnknownReport.test_blank_reason_is_never_empty) ... ok
test_cli_needs_no_session_or_rates (test_cost.UnknownReport.test_cli_needs_no_session_or_rates) ... ok
test_json_mode (test_cost.UnknownReport.test_json_mode) ... ok
test_markdown_has_unknowns_and_reason (test_cost.UnknownReport.test_markdown_has_unknowns_and_reason) ... ok
test_normal_mode_still_requires_session (test_cost.UnknownReport.test_normal_mode_still_requires_session) ... ok
test_reason_whitespace_collapsed (test_cost.UnknownReport.test_reason_whitespace_collapsed) ... ok
test_bad_cents_ignored (test_cursor.CursorReport.test_bad_cents_ignored) ... ok
test_bare_cloud_response_accepted (test_cursor.CursorReport.test_bare_cloud_response_accepted) ... ok
test_claude_mode_unchanged_default (test_cursor.CursorReport.test_claude_mode_unchanged_default) ... ok
test_cli_bad_file_exits_nonzero (test_cursor.CursorReport.test_cli_bad_file_exits_nonzero) ... /workspace/tests/pr-lifecycle/test_cursor.py:132: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmptllvks80/u.json' mode='w' encoding='UTF-8'>
  p = os.path.join(d, "u.json"); open(p, "w").write("not json")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_cli_cursor_mode_needs_no_session_or_rates (test_cursor.CursorReport.test_cli_cursor_mode_needs_no_session_or_rates) ... /workspace/tests/pr-lifecycle/test_cursor.py:46: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmp8_ppxnil/u.json' mode='w' encoding='UTF-8'>
  json.dump(data, open(p, "w"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_cloud_events_not_double_counted (test_cursor.CursorReport.test_cloud_events_not_double_counted) ... ok
test_cloud_only_is_tokens_only (test_cursor.CursorReport.test_cloud_only_is_tokens_only) ... ok
test_cloud_without_total_sums_runs (test_cursor.CursorReport.test_cloud_without_total_sums_runs) ... ok
test_empty_file_reports_unknown_with_reason (test_cursor.CursorReport.test_empty_file_reports_unknown_with_reason) ... ok
test_events_without_charged_cents_are_tokens_only (test_cursor.CursorReport.test_events_without_charged_cents_are_tokens_only) ... ok
test_local_uses_charged_cents_and_labels (test_cursor.CursorReport.test_local_uses_charged_cents_and_labels) ... ok
test_markdown_labels_each_basis_and_has_no_list_price (test_cursor.CursorReport.test_markdown_labels_each_basis_and_has_no_list_price) ... ok
test_never_sums_across_bases (test_cursor.CursorReport.test_never_sums_across_bases) ... ok
test_partial_pricing_is_disclosed (test_cursor.CursorReport.test_partial_pricing_is_disclosed) ... ok
test_refresh_twice_is_identical (test_cursor.CursorReport.test_refresh_twice_is_identical) ... /workspace/tests/pr-lifecycle/test_cursor.py:46: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpg72632i3/u.json' mode='w' encoding='UTF-8'>
  json.dump(data, open(p, "w"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
/workspace/tests/pr-lifecycle/test_cursor.py:46: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpocug2m3f/u.json' mode='w' encoding='UTF-8'>
  json.dump(data, open(p, "w"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_window_excludes_outside_events (test_cursor.CursorReport.test_window_excludes_outside_events) ... ok
test_agent_id_validated (test_cursor.Fetch.test_agent_id_validated) ... ok
test_api_error_is_specific (test_cursor.Fetch.test_api_error_is_specific) ... /workspace/tests/pr-lifecycle/test_cursor.py:233: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpcusx1_wb/k' mode='w' encoding='UTF-8'>
  kf = os.path.join(d, "k"); open(kf, "w").write("CURSOR_API_KEY=sekret\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_cloud_fetch (test_cursor.Fetch.test_cloud_fetch) ... ok
test_events_paginate_and_filter (test_cursor.Fetch.test_events_paginate_and_filter) ... ok
test_key_never_missing_silently (test_cursor.Fetch.test_key_never_missing_silently) ... /workspace/tests/pr-lifecycle/test_cursor.py:192: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmppsk042om/k' mode='w' encoding='UTF-8'>
  open(p, "w").write("# c\nCURSOR_API_KEY='sekret'\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
/workspace/tests/pr-lifecycle/test_cursor.py:194: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmppsk042om/k' mode='w' encoding='UTF-8'>
  open(p, "w").write("OTHER=1\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_key_not_a_cli_argument (test_cursor.Fetch.test_key_not_a_cli_argument) ... ok
test_main_without_key_exits_3 (test_cursor.Fetch.test_main_without_key_exits_3) ... ok
test_main_writes_normalized_json_that_report_reads (test_cursor.Fetch.test_main_writes_normalized_json_that_report_reads) ... /workspace/tests/pr-lifecycle/test_cursor.py:218: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmp0ftp03jz/k' mode='w' encoding='UTF-8'>
  kf = os.path.join(d, "k"); open(kf, "w").write("CURSOR_API_KEY=sekret\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_time_parsing (test_cursor.Fetch.test_time_parsing) ... ok
test_fresh_ok (test_refresh.CheckFresh.test_fresh_ok) ... ok
test_interim_refresh_does_not_pass_the_gate (test_refresh.CheckFresh.test_interim_refresh_does_not_pass_the_gate) ... ok
test_interim_total_fails (test_refresh.CheckFresh.test_interim_total_fails) ... ok
test_missing_09_cost_fails (test_refresh.CheckFresh.test_missing_09_cost_fails) ... ok
test_missing_total_fails (test_refresh.CheckFresh.test_missing_total_fails) ... ok
test_readme_newer_than_cost_is_fine (test_refresh.CheckFresh.test_readme_newer_than_cost_is_fine) ... ok
test_refresh_final_then_check_then_stale_then_refresh_again (test_refresh.CheckFresh.test_refresh_final_then_check_then_stale_then_refresh_again) ... ok
test_service_down_fails_closed (test_refresh.CheckFresh.test_service_down_fails_closed) ... ok
test_stale_09_cost_fails_and_names_the_stage (test_refresh.CheckFresh.test_stale_09_cost_fails_and_names_the_stage) ... ok
test_unknown_total_that_is_final_passes (test_refresh.CheckFresh.test_unknown_total_that_is_final_passes) ... ok
test_explicit_session_wins (test_refresh.FindSession.test_explicit_session_wins) ... ok
test_flags_form_tolerates_quotes_and_line_continuations (test_refresh.FindSession.test_flags_form_tolerates_quotes_and_line_continuations) ... ok
test_match_across_read_chunks (test_refresh.FindSession.test_match_across_read_chunks) ... ok
test_newest_local_session_that_mentions_the_pr (test_refresh.FindSession.test_newest_local_session_that_mentions_the_pr) ... ok
test_no_git_toplevel_only_checks_the_cwd (test_refresh.FindSession.test_no_git_toplevel_only_checks_the_cwd) ... ok
test_old_sessions_elsewhere_are_ignored (test_refresh.FindSession.test_old_sessions_elsewhere_are_ignored) ... ok
test_project_key_matches_claude_code (test_refresh.FindSession.test_project_key_matches_claude_code) ... ok
test_reference_must_be_exact (test_refresh.FindSession.test_reference_must_be_exact) ... ok
test_refresh_command_flags_count_as_a_mention (test_refresh.FindSession.test_refresh_command_flags_count_as_a_mention) ... ok
test_session_started_in_another_repo_is_found (test_refresh.FindSession.test_session_started_in_another_repo_is_found) ... ok
test_unrelated_home_session_is_never_used (test_refresh.FindSession.test_unrelated_home_session_is_never_used) ... ok
test_walk_up_stops_at_git_toplevel (test_refresh.FindSession.test_walk_up_stops_at_git_toplevel) ... ok
test_only_the_user_config_beside_the_script_is_default (test_refresh.Helpers.test_only_the_user_config_beside_the_script_is_default) ... ok
test_simple_yaml_fallback (test_refresh.Helpers.test_simple_yaml_fallback) ... ok
test_token_formats_roundtrip (test_refresh.Helpers.test_token_formats_roundtrip) ... ok
test_201_created_is_success (test_refresh.NeverFails.test_201_created_is_success) ... ok
test_bad_arguments (test_refresh.NeverFails.test_bad_arguments) ... ok
test_key_never_printed_even_on_error (test_refresh.NeverFails.test_key_never_printed_even_on_error) ... ok
test_missing_api_key (test_refresh.NeverFails.test_missing_api_key) ... ok
test_missing_config (test_refresh.NeverFails.test_missing_config) ... ok
test_post_failure_does_not_raise (test_refresh.NeverFails.test_post_failure_does_not_raise) ... ok
test_service_down (test_refresh.NeverFails.test_service_down) ... ok
test_unexpected_exception_still_posts_unknown (test_refresh.NeverFails.test_unexpected_exception_still_posts_unknown) ... ok
test_figures_within_ten_percent_are_kept_and_larger_gaps_replaced (test_refresh.ReadmeRules.test_figures_within_ten_percent_are_kept_and_larger_gaps_replaced) ... ok
test_no_readme_still_posts_cost (test_refresh.ReadmeRules.test_no_readme_still_posts_cost) ... ok
test_pointer_or_blank_cells_become_figures_or_unknown (test_refresh.ReadmeRules.test_pointer_or_blank_cells_become_figures_or_unknown) ... ok
test_total_line_is_unique_and_inserted_after_the_table (test_refresh.ReadmeRules.test_total_line_is_unique_and_inserted_after_the_table) ... ok
test_unwindowed_row_keeps_real_figures_from_pr_prepare (test_refresh.ReadmeRules.test_unwindowed_row_keeps_real_figures_from_pr_prepare) ... ok
test_api_error_reason_and_no_key_leak (test_refresh.RefreshCursor.test_api_error_reason_and_no_key_leak) ... ok
test_cloud_agent_source (test_refresh.RefreshCursor.test_cloud_agent_source) ... ok
test_key_not_configured_reason (test_refresh.RefreshCursor.test_key_not_configured_reason) ... ok
test_later_success_replaces_unknown (test_refresh.RefreshCursor.test_later_success_replaces_unknown) ... ok
test_local_session_uses_first_commit_window_and_labels_basis (test_refresh.RefreshCursor.test_local_session_uses_first_commit_window_and_labels_basis) ... ok
test_local_window_unknown (test_refresh.RefreshCursor.test_local_window_unknown) ... ok
test_cursor_double_run_is_identical (test_refresh.RefreshFinalAndIdempotence.test_cursor_double_run_is_identical) ... ok
test_double_run_is_identical (test_refresh.RefreshFinalAndIdempotence.test_double_run_is_identical) ... ok
test_final_drops_interim_and_adds_footer (test_refresh.RefreshFinalAndIdempotence.test_final_drops_interim_and_adds_footer) ... ok
test_final_keeps_an_existing_result_and_accepts_an_override (test_refresh.RefreshFinalAndIdempotence.test_final_keeps_an_existing_result_and_accepts_an_override) ... ok
test_interim_adds_no_footer (test_refresh.RefreshFinalAndIdempotence.test_interim_adds_no_footer) ... ok
test_missing_card_is_fetched_and_posted_to_the_shared_slot (test_refresh.RefreshTranscript.test_missing_card_is_fetched_and_posted_to_the_shared_slot) ... ok
test_model_prices_without_a_card (test_refresh.RefreshTranscript.test_model_prices_without_a_card) ... ok
test_no_rates_is_unknown_with_reason (test_refresh.RefreshTranscript.test_no_rates_is_unknown_with_reason) ... ok
test_rate_card_lookback_skips_invalid_and_labels_as_of (test_refresh.RefreshTranscript.test_rate_card_lookback_skips_invalid_and_labels_as_of) ... ok
test_row_cells_follow_the_rules (test_refresh.RefreshTranscript.test_row_cells_follow_the_rules) ... ok
test_script_error_is_unknown_with_reason (test_refresh.RefreshTranscript.test_script_error_is_unknown_with_reason) ... ok
test_total_is_tokens_only_when_a_model_has_no_price (test_refresh.RefreshTranscript.test_total_is_tokens_only_when_a_model_has_no_price) ... ok
test_transcript_source_posts_cost_and_rewrites_readme (test_refresh.RefreshTranscript.test_transcript_source_posts_cost_and_rewrites_readme) ... ok
test_no_source_is_unknown_with_reason_everywhere (test_refresh.RefreshUnknown.test_no_source_is_unknown_with_reason_everywhere) ... ok
test_caller_rows_win_and_missing_rows_are_added (test_refresh.ReviewStages.test_caller_rows_win_and_missing_rows_are_added) ... ok
test_late_pr_mention_does_not_hide_rounds (test_refresh.ReviewStages.test_late_pr_mention_does_not_hide_rounds) ... ok
test_no_rounds_no_stages (test_refresh.ReviewStages.test_no_rounds_no_stages) ... ok
test_non_list_stages_override_is_left_alone (test_refresh.ReviewStages.test_non_list_stages_override_is_left_alone) ... ok
test_readme_links_do_not_stretch_the_last_round (test_refresh.ReviewStages.test_readme_links_do_not_stretch_the_last_round) ... ok
test_refresh_fills_review_row_cells (test_refresh.ReviewStages.test_refresh_fills_review_row_cells) ... ok
test_round_named_in_the_same_turn_as_the_next_has_no_window_and_does_not_crash (test_refresh.ReviewStages.test_round_named_in_the_same_turn_as_the_next_has_no_window_and_does_not_crash) ... ok
test_round_one_starts_after_earlier_stages (test_refresh.ReviewStages.test_round_one_starts_after_earlier_stages) ... ok
test_windows_are_contiguous_and_skip_agent_prompts (test_refresh.ReviewStages.test_windows_are_contiguous_and_skip_agent_prompts) ... ok

----------------------------------------------------------------------
Ran 117 tests in 2.659s

OK
test_referenced_files_exist (test_cross_skill_refs.CrossSkillRefs.test_referenced_files_exist) ... ok
test_references_are_found (test_cross_skill_refs.CrossSkillRefs.test_references_are_found) ... ok
test_skill_names_are_unique (test_cross_skill_refs.CrossSkillRefs.test_skill_names_are_unique) ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.026s

OK
````

Exit code: 0

## connect.py selftest

Command:

````bash
python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
````

Output:

````text
selftest: ok (75 cases)
````

Exit code: 0

## connect.py selftest under python3 -O

Command:

````bash
python3 -O skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
````

Output:

````text
selftest: ok (75 cases)
````

Exit code: 0

## connect.py validate

Command:

````bash
python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py validate
````

Output:

````text
ok: 11 servers (11 hosted, 0 local), 3 routes
ok: allowlist covers 11 hosted servers, 6 with a read tool, 11 with a todo
````

Exit code: 0

## quickstart gate selftest

Command:

````bash
python3 tests/connect-mcp/quickstart_check.py selftest
````

Output:

````text
ok: quickstart passes every rule
bite status-not-emitted: caught
bite status-undocumented: caught
bite unconfirmed-named: caught
bite server-url-pasted: caught
bite url-pasted: caught
bite account-pasted: caught
bite token-step-unmarked: caught
selftest: ok (8 checks)
````

Exit code: 0

## skills-ref validate, patched 0.1.5 (public npm tarball plus the repo patch, run directly)

Not the pnpm-pinned run. Deps come from public npm, not the lockfile. The pinned run is the CI validate job, shown below.

Command:

````bash
node dist/cli.js validate /workspace/skills/engineering/agent-tooling/connect-mcp
````

Output:

````text
Valid skill: /workspace/skills/engineering/agent-tooling/connect-mcp
````

Exit code: 0

## skills-ref validate, unpatched 0.1.5 (public npm tarball, no repo patch)

Command:

````bash
node dist/cli.js validate /workspace/skills/engineering/agent-tooling/connect-mcp
````

Output:

````text
Validation failed for /workspace/skills/engineering/agent-tooling/connect-mcp:
  - Unexpected fields in frontmatter: disable-model-invocation. Only allowed-tools, compatibility, description, license, metadata, name are allowed.
````

Exit code: 1

## Repo pack verifier, with pnpm pack --json mapped to npm pack --json

The shim is a local stand-in for pnpm pack. The verifier script is unchanged.

Command:

````bash
env -u CI PATH=/tmp/packshim:$PATH node .github/scripts/verify-pack-contents.mjs; rc=$?; echo verify-exit=$rc; exit $rc
````

Output:

````text
Pack verification passed: workiva-agent-skills-0.0.42.tgz has 76 files, no development-only paths, and all 4 marketplace skills.
verify-exit=0
````

Exit code: 0

## npm pack dry run, quickstart presence

Command:

````bash
npm pack --dry-run --json --ignore-scripts 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin)[0]; fs=[f['path'] for f in d['files']]; print('files', len(fs)); print('quickstart in pack:', any('quickstart' in f for f in fs))"
````

Output:

````text
files 76
quickstart in pack: False
````

Exit code: 0

## pnpm validate:skills (local)

Cannot run locally: the Artifactory registry needs credentials this VM does not have. The same command passed in CI, shown below.

Command:

````bash
cd /workspace && timeout 200 pnpm validate:skills > /tmp/pvs.log 2>&1; rc=$?; head -15 /tmp/pvs.log; echo "(first 15 of $(wc -l < /tmp/pvs.log) lines)"; exit $rc
````

Output:

````text
[WARN] Unsupported engine: wanted: {"node":"^24.0.0"} (current: {"node":"v22.23.3","pnpm":"11.13.1"})
? Verifying lockfile against supply-chain policies (4 entries)...
Lockfile is up to date, resolution step is skipped
Progress: resolved 1, reused 0, downloaded 0, added 0
Packages: +4
++++
✗ Lockfile failed supply-chain policy check (4 entries in 57ms)
[ERR_PNPM_FETCH_401] GET https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/argparse:  - 401

No authorization header was set for the request.

These authorization settings were found:
@jsr:registry=https://npm.jsr.io/
[ERROR] Command failed with exit code 1: /exec-daemon/node /home/ubuntu/.cache/node/corepack/v1/pnpm/11.13.1/bin/pnpm.mjs install

(first 15 of 26 lines)
````

Exit code: 1

## pnpm test:pack (local)

Cannot run locally for the same reason. The clean master worktree fails the same way, so the failure is not from this branch.

Command:

````bash
cd /workspace && timeout 240 pnpm test:pack > /tmp/tp.log 2>&1; rc=$?; head -15 /tmp/tp.log; echo "(first 15 of $(wc -l < /tmp/tp.log) lines)"; exit $rc
````

Output:

````text
[WARN] Unsupported engine: wanted: {"node":"^24.0.0"} (current: {"node":"v22.23.3","pnpm":"11.13.1"})
? Verifying lockfile against supply-chain policies (4 entries)...
Lockfile is up to date, resolution step is skipped
Progress: resolved 1, reused 0, downloaded 0, added 0
Packages: +4
++++
✗ Lockfile failed supply-chain policy check (4 entries in 59ms)
[ERR_PNPM_FETCH_401] GET https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/commander:  - 401

No authorization header was set for the request.

These authorization settings were found:
@jsr:registry=https://npm.jsr.io/
[ERROR] Command failed with exit code 1: /exec-daemon/node /home/ubuntu/.cache/node/corepack/v1/pnpm/11.13.1/bin/pnpm.mjs install

(first 15 of 26 lines)
````

Exit code: 1

## Clean master worktree: pnpm test:pack (baseline)

Command:

````bash
cd /workspace && rm -rf /tmp/base-wt && git worktree add --detach /tmp/base-wt master >/dev/null 2>&1 && (cd /tmp/base-wt && timeout 240 pnpm test:pack > /tmp/base-tp.log 2>&1; echo $? > /tmp/base-rc); grep -m2 -E 'Verifying lockfile|ERR_PNPM' /tmp/base-tp.log; cd /workspace && git worktree remove --force /tmp/base-wt && git worktree prune && exit $(cat /tmp/base-rc)
````

Output:

````text
? Verifying lockfile against supply-chain policies (4 entries)...
[ERR_PNPM_FETCH_401] GET https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/js-yaml:  - 401
````

Exit code: 1

## Skill scanner before the extraction: scan_skill.py at commit 8472428 in a clean worktree

Command:

````bash
rm -rf /tmp/pre-wt && git worktree add --detach /tmp/pre-wt 8472428 >/dev/null 2>&1 && python3 /tmp/pre-wt/.github/scripts/skill-scanner/scan_skill.py /tmp/pre-wt/skills/engineering/agent-tooling/connect-mcp | python3 -c "import json,sys; d=json.load(sys.stdin); print('finding_counts', d['finding_counts'], 'total', d['total_findings']); [print(f['severity'], f['type'], f['location'], '|', f.get('evidence','')) for f in d['findings'] if f['severity'] in ('critical','high')]"; git worktree remove --force /tmp/pre-wt; git worktree prune; echo cleaned
````

Output:

````text
finding_counts {'high': 21, 'critical': 8} total 29
high Dangerous Code Pattern scripts/connect.py:195 | return f"~/{client.config_rel}"
high Dangerous Code Pattern scripts/connect.py:201 | config_path = home / client.config_rel
high Dangerous Code Pattern scripts/connect.py:268 | config = home / client.config_rel
high Dangerous Code Pattern scripts/connect.py:1531 | _selftest_mkdir(home, ".config", "Cursor")
high Dangerous Code Pattern scripts/connect.py:1536 | _expect(cursor.evidence, ("~/.config/Cursor",))
high Dangerous Code Pattern scripts/connect.py:1564 | _selftest_mkdir(home, ".config", "Cursor")
high Dangerous Code Pattern scripts/connect.py:1602 | _selftest_mkdir(home, ".config", "Cursor")
high Dangerous Code Pattern scripts/connect.py:1637 | _selftest_mkdir(home, ".config", "Cursor")
critical Dangerous Code Pattern scripts/connect.py:1715 | _selftest_write_json(home / ".claude.json", {"mcpServers": []})
high Dangerous Code Pattern scripts/connect.py:1731 | _selftest_mkdir(home, ".config", "Cursor")
critical Dangerous Code Pattern scripts/connect.py:1794 | _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
high Dangerous Code Pattern scripts/connect.py:1815 | _selftest_mkdir(home, ".config", "Cursor")
critical Dangerous Code Pattern scripts/connect.py:1819 | _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
high Dangerous Code Pattern scripts/connect.py:1846 | _selftest_mkdir(home, ".config", "Cursor")
high Dangerous Code Pattern scripts/connect.py:1903 | _selftest_mkdir(home, ".config", "Cursor")
critical Dangerous Code Pattern scripts/connect.py:1988 | _selftest_write_json(home / ".claude.json", {"keep": 1, "mcpServers": {}})
critical Dangerous Code Pattern scripts/connect.py:2040 | _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
high Dangerous Code Pattern scripts/connect.py:2078 | _selftest_mkdir(home, ".config", "Cursor")
critical Dangerous Code Pattern scripts/connect.py:2098 | _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
critical Dangerous Code Pattern scripts/connect.py:2099 | _selftest_write_json(home / ".claude/plugins/installed_plugins.json", {"plugins": {}})
critical Dangerous Code Pattern scripts/connect.py:2883 | _selftest_write_json(home / ".claude.json", {"mcpServers": {}})
high Dangerous Code Pattern scripts/connect.py:3350 | "detect": ["Cursor desktop: found (~/.config/Cursor)", "Claude Code: not found"],
high Dangerous Code Pattern scripts/connect.py:3352 | "Cursor desktop: found (~/.config/Cursor)",
high Dangerous Code Pattern scripts/connect.py:3433 | "Cursor desktop: found (~/.config/Cursor)",
high Dangerous Code Pattern scripts/connect.py:3437 | "Cursor desktop: found (~/.config/Cursor)",
high Dangerous Code Pattern scripts/connect.py:3520 | "Cursor desktop: found (~/.config/Cursor)",
high Dangerous Code Pattern scripts/connect.py:3524 | "Cursor desktop: found (~/.config/Cursor)",
high Dangerous Code Pattern scripts/connect.py:3593 | "Cursor desktop: found (~/.config/Cursor)",
high Dangerous Code Pattern scripts/connect.py:3597 | "Cursor desktop: found (~/.config/Cursor)",
cleaned
````

Exit code: 0

## Skill scanner, scan_skill.py on the committed skill (current head)

Command:

````bash
python3 .github/scripts/skill-scanner/scan_skill.py skills/engineering/agent-tooling/connect-mcp | python3 -c "import json,sys; d=json.load(sys.stdin); print('finding_counts', d['finding_counts'], 'total', d['total_findings']); [print(f['severity'], f['type'], f['location'], '|', f.get('evidence','')) for f in d['findings'] if f['severity'] in ('critical','high')]"
````

Output:

````text
finding_counts {'high': 3} total 3
high Dangerous Code Pattern scripts/connect.py:195 | return f"~/{client.config_rel}"
high Dangerous Code Pattern scripts/connect.py:201 | config_path = home / client.config_rel
high Dangerous Code Pattern scripts/connect.py:268 | config = home / client.config_rel
````

Exit code: 0

## Skill scanner, CI wrapper (run_skill_scan.py) against master, then the report

Command:

````bash
python3 .github/scripts/skill-scanner/run_skill_scan.py --base $(git rev-parse master) >/tmp/rss.out 2>&1; echo wrapper-exit=$?; cat skill-scan-report.md; rm -f skill-scan-report.md
````

Output:

````text
wrapper-exit=0
<!-- skill-scanner-report -->
## Skill Security Scan

Scanned **1** changed skill(s) with the [skill-scanner](https://github.com/getsentry/skills/tree/main/skills/skill-scanner) static analyzer.

**Result: 3 finding(s), 3 blocking (critical/high).** This check fails until blocking findings are resolved or determined to be false positives by a maintainer.

### `skills/engineering/agent-tooling/connect-mcp`

**3 finding(s)** (3 high)

| Severity | Type | Location | Description |
|---|---|---|---|
| high | Dangerous Code Pattern | <code>scripts/connect.py:195</code> | Sensitive directory access<br><code>return f&quot;~/{client.config_rel}&quot;</code> |
| high | Dangerous Code Pattern | <code>scripts/connect.py:201</code> | Sensitive directory access<br><code>config_path = home / client.config_rel</code> |
| high | Dangerous Code Pattern | <code>scripts/connect.py:268</code> | Sensitive directory access<br><code>config = home / client.config_rel</code> |

---
_Findings come from static pattern matching and may be false positives (e.g., security-related skills legitimately reference attack patterns). Review each finding in context before acting on it._
````

Exit code: 0

## Mutation check: wrong client label in _tilde, selftest must fail

Command:

````bash
rm -rf /tmp/bite && mkdir -p /tmp/bite && cp -r skills tests /tmp/bite/ && cd /tmp/bite && python3 - <<'PY'
p='skills/engineering/agent-tooling/connect-mcp/scripts/connect.py'
s=open(p).read()
old='    return "~/" + rel.as_posix()'
assert s.count(old)==1
open(p,'w').write(s.replace(old,'    return "~/x/" + rel.as_posix()'))
PY
python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest > /tmp/mut.log 2>&1; rc=$?; tail -2 /tmp/mut.log; cd /workspace && rm -rf /tmp/bite; exit $rc
````

Output:

````text
FAIL harness-both-identical: detect: got (0, ['Cursor desktop: found (~/x/.config/Cursor)', 'Claude Code: found (~/x/.claude.json)']), want (0, ['Cursor desktop: found (~/.config/Cursor)', 'Claude Code: found (~/.claude.json)'])
FAIL harness-plugin-supplied: detect: got (0, ['Cursor desktop: found (~/x/.config/Cursor)', 'Claude Code: found (~/x/.claude.json)']), want (0, ['Cursor desktop: found (~/.config/Cursor)', 'Claude Code: found (~/.claude.json)'])
````

Exit code: 1

## Patch collision: merge-tree of this branch against PR 201 head

merge-tree exits 1 when it finds conflicts, so the exit code here is the conflict signal.

Command:

````bash
cd /workspace && git fetch -q origin ptai-383-move-plugin-from-ai-marketplace && git merge-tree --write-tree --name-only --messages HEAD FETCH_HEAD > /tmp/mt.log 2>&1; rc=$?; head -20 /tmp/mt.log; exit $rc
````

Output:

````text
48b6469aeb0ead55f21f5e3a780d3bb4e3f65640
patches/skills-ref@0.1.5.patch
pnpm-lock.yaml

Auto-merging patches/skills-ref@0.1.5.patch
CONFLICT (add/add): Merge conflict in patches/skills-ref@0.1.5.patch
Auto-merging pnpm-lock.yaml
CONFLICT (content): Merge conflict in pnpm-lock.yaml
````

Exit code: 1

## Field usage in the repo on master

Command:

````bash
git grep -n 'disable-model-invocation' master -- . | wc -l | sed 's/^/matching lines on master: /'
````

Output:

````text
matching lines on master: 0
````

Exit code: 0

## Patch and lockfile hash agreement

Command:

````bash
sha256sum patches/skills-ref@0.1.5.patch && grep -n patch_hash pnpm-lock.yaml
````

Output:

````text
5bbf352776926f25be838f08097e92674d39cc93659d876b8b53b77618fdd4bc  patches/skills-ref@0.1.5.patch
16:        version: 0.1.5(patch_hash=5bbf352776926f25be838f08097e92674d39cc93659d876b8b53b77618fdd4bc)
46:  skills-ref@0.1.5(patch_hash=5bbf352776926f25be838f08097e92674d39cc93659d876b8b53b77618fdd4bc):
````

Exit code: 0
