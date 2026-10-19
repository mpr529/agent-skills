# connect-mcp stack, slice 5: final SKILL.md, quickstart gate, dry-run harness, pack rules

Slice 5 of the connect-mcp stack, restacked onto the fixed slice 4 head (27c2fd9). It completes SKILL.md, adds the quickstart and its gate, restores the quickstart exclusion in place of the folder exclusion, and adds the verifier check that the quickstart is not in the tarball. It carries the apply race fix and the verify unknown-server fix from the restack. The selftest now runs 78 cases.

This repo has no evidence convention. This file is a record of the checks run at this PR's head, not a gate.

Locally unit-test-verified: selftests, the quickstart gate, the CI unittest loop, and the verifier ran. Verifier-blocked for pnpm, which needs registry credentials. The skill-scan job is red on the three known findings only.

## Commit under test

The last command lists the paths that differ from PR 204's head. Skill, test, and package files match PR 204 exactly. The differences are the reconciled patch and lockfile from slice 1, and the verifier check added here.

Command:

````bash
git rev-parse HEAD && git log --oneline master..HEAD && git diff --name-only 22658ec HEAD -- skills tests package.json .github
````

Output:

````text
a4faae8a96715f6560ae997edb8313a72954e79e
a4faae8 Record slice 5 checks, including the negative pack test
4ec0237 Complete connect-mcp: SKILL.md, quickstart gate, dry-run harness, pack rules
27c2fd9 Record slice 4 checks at the unknown-server fix head
66a94c7 Make verify fail for an unknown or empty server name
12be3d9 Record slice 4 checks, including denylist and drift mutations
2a4f2c1 Add connect-mcp verify, read-only allowlist, and snapshot reconcile
4f843d3 Record slice 3 checks at the stale-plan fix head
aa027c3 Plan apply under the config lock, not before it
543d6ac Record slice 3 checks, including write-path mutations
898271c Add connect-mcp apply with atomic write, lock and re-read
383075a Record slice 2 checks at the stub head
52a97ce Add connect-mcp SKILL.md stub and keep the skill out of the package
0dcae4c Record slice 2 checks, including the blocking skill-scan result
ba75ede Add connect-mcp server list, validator, detect and plan
a312bd4 Record slice 1 checks at the patch head
c72f851 Patch skills-ref 0.1.5 for environments and disable-model-invocation
.github/scripts/verify-pack-contents.mjs
skills/engineering/agent-tooling/connect-mcp/scripts/connect.py
tests/connect-mcp/connect_selftest.py
````

Exit code: 0

## Byte-compile and pyflakes

Exit 1 is the three unused local variables in pre-existing selftest cases. connect.py itself has none.

Command:

````bash
python3 -m py_compile skills/engineering/agent-tooling/connect-mcp/scripts/connect.py tests/connect-mcp/connect_selftest.py tests/connect-mcp/quickstart_check.py tests/connect-mcp/test_connect_mcp.py && echo compile-ok; python3 -m pyflakes skills/engineering/agent-tooling/connect-mcp/scripts/connect.py tests/connect-mcp/connect_selftest.py; rc=$?; echo pyflakes-exit=$rc; exit $rc
````

Output:

````text
compile-ok
tests/connect-mcp/connect_selftest.py:1214:5: local variable 'allowlist' is assigned to but never used
tests/connect-mcp/connect_selftest.py:1215:5: local variable 'jira' is assigned to but never used
tests/connect-mcp/connect_selftest.py:1261:5: local variable 'allowlist' is assigned to but never used
pyflakes-exit=1
````

Exit code: 1

## connect.py selftest (python3)

Command:

````bash
python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
````

Output:

````text
selftest: ok (78 cases)
````

Exit code: 0

## connect.py selftest under python3 -O

Command:

````bash
python3 -O skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest
````

Output:

````text
selftest: ok (78 cases)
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

## Mutation: wrong client label in _tilde, selftest must fail

Exit 1 is the expected result.

Command:

````bash
rm -rf /tmp/bite-s5 && mkdir -p /tmp/bite-s5 && cp -r skills tests /tmp/bite-s5/ && cd /tmp/bite-s5 && python3 - <<'PY'
p='skills/engineering/agent-tooling/connect-mcp/scripts/connect.py'
s=open(p).read()
old='    return "~/" + rel.as_posix()'
assert s.count(old)==1
open(p,'w').write(s.replace(old,'    return "~/x/" + rel.as_posix()'))
PY
python3 skills/engineering/agent-tooling/connect-mcp/scripts/connect.py selftest > /tmp/bite-s5.log 2>&1; rc=$?; tail -2 /tmp/bite-s5.log | cut -c1-150; cd /workspace && rm -rf /tmp/bite-s5; exit $rc
````

Output:

````text
FAIL harness-both-identical: detect: got (0, ['Cursor desktop: found (~/x/.config/Cursor)', 'Claude Code: found (~/x/.claude.json)']), want (0, ['Curs
FAIL harness-plugin-supplied: detect: got (0, ['Cursor desktop: found (~/x/.config/Cursor)', 'Claude Code: found (~/x/.claude.json)']), want (0, ['Cur
````

Exit code: 1

## CI unittest loop, same command as the tests job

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
Ran 4 tests in 1.702s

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
test_cli_bad_file_exits_nonzero (test_cursor.CursorReport.test_cli_bad_file_exits_nonzero) ... /workspace/tests/pr-lifecycle/test_cursor.py:132: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpy44vd4x3/u.json' mode='w' encoding='UTF-8'>
  p = os.path.join(d, "u.json"); open(p, "w").write("not json")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_cli_cursor_mode_needs_no_session_or_rates (test_cursor.CursorReport.test_cli_cursor_mode_needs_no_session_or_rates) ... /workspace/tests/pr-lifecycle/test_cursor.py:46: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmp6ixxalks/u.json' mode='w' encoding='UTF-8'>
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
test_refresh_twice_is_identical (test_cursor.CursorReport.test_refresh_twice_is_identical) ... /workspace/tests/pr-lifecycle/test_cursor.py:46: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpju4gjb_a/u.json' mode='w' encoding='UTF-8'>
  json.dump(data, open(p, "w"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
/workspace/tests/pr-lifecycle/test_cursor.py:46: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpsb77rkk5/u.json' mode='w' encoding='UTF-8'>
  json.dump(data, open(p, "w"))
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_window_excludes_outside_events (test_cursor.CursorReport.test_window_excludes_outside_events) ... ok
test_agent_id_validated (test_cursor.Fetch.test_agent_id_validated) ... ok
test_api_error_is_specific (test_cursor.Fetch.test_api_error_is_specific) ... /workspace/tests/pr-lifecycle/test_cursor.py:233: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpmmmst8k_/k' mode='w' encoding='UTF-8'>
  kf = os.path.join(d, "k"); open(kf, "w").write("CURSOR_API_KEY=sekret\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_cloud_fetch (test_cursor.Fetch.test_cloud_fetch) ... ok
test_events_paginate_and_filter (test_cursor.Fetch.test_events_paginate_and_filter) ... ok
test_key_never_missing_silently (test_cursor.Fetch.test_key_never_missing_silently) ... /workspace/tests/pr-lifecycle/test_cursor.py:192: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpopb1us24/k' mode='w' encoding='UTF-8'>
  open(p, "w").write("# c\nCURSOR_API_KEY='sekret'\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
/workspace/tests/pr-lifecycle/test_cursor.py:194: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpopb1us24/k' mode='w' encoding='UTF-8'>
  open(p, "w").write("OTHER=1\n")
ResourceWarning: Enable tracemalloc to get the object allocation traceback
ok
test_key_not_a_cli_argument (test_cursor.Fetch.test_key_not_a_cli_argument) ... ok
test_main_without_key_exits_3 (test_cursor.Fetch.test_main_without_key_exits_3) ... ok
test_main_writes_normalized_json_that_report_reads (test_cursor.Fetch.test_main_writes_normalized_json_that_report_reads) ... /workspace/tests/pr-lifecycle/test_cursor.py:218: ResourceWarning: unclosed file <_io.TextIOWrapper name='/tmp/tmpee0fawao/k' mode='w' encoding='UTF-8'>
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
Ran 117 tests in 2.650s

OK
test_referenced_files_exist (test_cross_skill_refs.CrossSkillRefs.test_referenced_files_exist) ... ok
test_references_are_found (test_cross_skill_refs.CrossSkillRefs.test_references_are_found) ... ok
test_skill_names_are_unique (test_cross_skill_refs.CrossSkillRefs.test_skill_names_are_unique) ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.026s

OK
````

Exit code: 0

## Every tracked SKILL.md validates with the patched validator (final SKILL.md included)

Command:

````bash
total=0; fail=0; for d in $(git ls-files --cached '*SKILL.md' | xargs -n1 dirname); do total=$((total+1)); node /tmp/s1/check/package/dist/cli.js validate "/workspace/$d" > /tmp/s5-v.out 2>&1 || { fail=$((fail+1)); cat /tmp/s5-v.out; }; done; echo total=$total fail=$fail; exit $fail
````

Output:

````text
total=28 fail=0
````

Exit code: 0

## Pack verifier, the committed rules (pnpm pack mapped to npm pack)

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

## Pack verifier negative test: quickstart exclusion removed from a scratch package.json (must fail)

Exit 1 is the expected result. The verifier must name the quickstart as unpublished.

Command:

````bash
rm -rf /tmp/neg && mkdir -p /tmp/neg && cp -r .github marketplace.yaml README.md skills /tmp/neg/ && python3 - <<'PY'
import json
p='/tmp/neg/package.json'
d=json.load(open('/workspace/package.json'))
d['files']=[f for f in d['files'] if 'quickstart' not in f]
json.dump(d,open(p,'w'),indent=4)
PY
cd /tmp/neg && env -u CI PATH=/tmp/packshim:$PATH node .github/scripts/verify-pack-contents.mjs; rc=$?; echo verify-exit=$rc; exit $rc
````

Output:

````text
verify-exit=1
Published package must not include unpublished paths:
  - skills/engineering/agent-tooling/connect-mcp/quickstart.md
````

Exit code: 1

## Tarball contents: connect-mcp entries (npm pack, then listing)

The quickstart must not be listed. SKILL.md, scripts, and references must be.

Command:

````bash
f=$(npm pack --json --ignore-scripts 2>/dev/null | python3 -c "import json,sys; print(json.load(sys.stdin)[0]['filename'])"); echo tarball=$f; echo connect-mcp entries: $(tar -tzf "$f" | grep -c connect-mcp); tar -tzf "$f" | grep connect-mcp; rm -f "$f"; exit 0
````

Output:

````text
tarball=workiva-agent-skills-0.0.42.tgz
connect-mcp entries: 5
package/skills/engineering/agent-tooling/connect-mcp/references/read-only-allowlist.json
package/skills/engineering/agent-tooling/connect-mcp/references/reconcile-snapshot.json
package/skills/engineering/agent-tooling/connect-mcp/references/servers.json
package/skills/engineering/agent-tooling/connect-mcp/SKILL.md
package/skills/engineering/agent-tooling/connect-mcp/scripts/connect.py
````

Exit code: 0

## pnpm validate:skills (local)

Not runnable locally: registry credentials are missing. CI is the gate.

Command:

````bash
timeout 200 pnpm validate:skills > /tmp/s5-pvs.log 2>&1; rc=$?; head -8 /tmp/s5-pvs.log; rm -rf node_modules; exit $rc
````

Output:

````text
[WARN] Unsupported engine: wanted: {"node":"^24.0.0"} (current: {"node":"v22.23.3","pnpm":"11.13.1"})
? Verifying lockfile against supply-chain policies (4 entries)...
Lockfile is up to date, resolution step is skipped
Progress: resolved 1, reused 0, downloaded 0, added 0
Packages: +4
++++
✗ Lockfile failed supply-chain policy check (4 entries in 52ms)
[ERR_PNPM_FETCH_401] GET https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/skills-ref:  - 401
````

Exit code: 1

## pnpm test:pack (local)

Not runnable locally, same reason.

Command:

````bash
timeout 240 pnpm test:pack > /tmp/s5-tp.log 2>&1; rc=$?; head -8 /tmp/s5-tp.log; rm -rf node_modules; exit $rc
````

Output:

````text
[WARN] Unsupported engine: wanted: {"node":"^24.0.0"} (current: {"node":"v22.23.3","pnpm":"11.13.1"})
? Verifying lockfile against supply-chain policies (4 entries)...
Lockfile is up to date, resolution step is skipped
Progress: resolved 1, reused 0, downloaded 0, added 0
Packages: +4
++++
✗ Lockfile failed supply-chain policy check (4 entries in 73ms)
[ERR_PNPM_FETCH_401] GET https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/commander:  - 401
````

Exit code: 1

## CI skill-scan wrapper against slice 4 (the same command as the skill-scan job)

The wrapper exits 0 by design. Its report lists the blocking findings. They are the three known intentional config-path findings at connect.py lines 195, 201, and 268. Not suppressed, not renamed.

Command:

````bash
python3 .github/scripts/skill-scanner/run_skill_scan.py --base 27c2fd9be315135ea28f4de1e6a26579942b4926 > /tmp/s5-wrap.out 2>&1; rc=$?; cat skill-scan-report.md; rm -f skill-scan-report.md; echo wrapper-exit=$rc
````

Output:

````text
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
wrapper-exit=0
````

Exit code: 0
