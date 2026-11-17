# Source contract and judge

Load while planning behavior or evaluating acceptance.

- Inventory the source boundary and real consumers. Give every public surface a
  `keep`, `relocate`, or `eliminate` disposition with evidence.
- Decide recurring translation questions once in the target decisions:
  ownership, nullability, errors, numeric semantics, and other behavior the
  source leaves implicit. Do not let separate slices invent different answers.
- Map slice dependencies before implementation. Detect cycles and check both
  source-package and target-package seams so work is ordered by observable
  capability rather than file count.
- Define stable behavior case IDs and executable checks before target work.
  Prefer source tests. `shared-oracle` means one committed corpus consumed by
  Dart and TypeScript with exact case-ID reconciliation. Separately maintained
  native expectations are `paired-native`, even if the cases correspond. A
  shared corpus is strongly recommended only when it is the clearest judge,
  never universally required. Record stable inputs, observable outputs, and
  Dart-first proof for every applicable case.
- Run every applicable case against untouched Dart first. A target-only green
  test is not parity evidence.
- Record accepted differences explicitly; do not silently normalize behavior.
- For application behavior, use the configured oracle from the campaign contract
  (`oracle.kind`, default Puppeteer, and `oracle.location`). Audit and
  strengthen the existing oracle cases that
  exercise the production selection seam before named plan approval. Freeze the
  approved case list, commands, and both flag states in `MIGRATION.md`. Run those
  frozen cases with the selection flag off (full Dart) and on (full TypeScript)
  during acceptance. A failure fallback to Dart is in scope only when the plan
  records that exception. Retain the oracle
  cases as independent source evidence until their retirement is separately
  reviewed. Converting them to a different framework is out of campaign scope.
  If no such case exists, or no environment can run one, that is a question,
  not a blocker: ask it when you find it, as a `browser test` or `source proof`
  stop-the-line question, and record the answer in the plan.
- Use deliberate mutations only when the frozen plan names a material-risk
  probe. Demonstrate the intended failure and restored-green result without
  weakening the oracle.
- Distinguish product failure from environment failure. Cite code/tests or a
  durable artifact summary, not a conversational claim.
- Bind review and acceptance evidence to `last_verified_sha`, the current
  semantic SHA. Later commits may update only this campaign's `RUN.md`; any
  other committed or dirty code, configuration, WORK, or MIGRATION change
  invalidates it.
