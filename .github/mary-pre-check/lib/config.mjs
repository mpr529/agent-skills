// Caps are pending Dustin's confirmation. Change them only here.
export const MAX_CALLS_PER_PR_PER_UTC_DAY = 6;
export const MAX_CALLS_PER_REPO_PER_UTC_DAY = 30;

export const DEBOUNCE_MS = 180_000;
export const SPOOF_RELIST_MS = 5_000;
export const TURN_TIMEOUT_MS = 15 * 60 * 1000;
export const TURN_POLL_MS = 5_000;
export const DELIVERY_TIMEOUT_MS = 120_000;

export const MAX_DIFF_FILES = 300;
export const MAX_PATCH_BYTES = 1_000_000;
export const MAX_TOTAL_PATCH_BYTES = 5_000_000;

export const TITLE_MAX = 120;
export const STATUS_REASON_MAX = 200;
export const SUMMARY_MAX_BYTES = 4096;

export const EXPECTED_SDK_VERSION = "0.7.7";
export const SLUG = "mary_infosec";
export const TEAM = "11975558";
export const REPO = "Workiva/agent-skills";
export const BASE_BRANCH = "master";
export const CHECK_NAME = "Mary pre-check (automated, not a security review)";
export const WORKFLOW_FILE = "mary-pre-check.yml";
export const WORKFLOW_PATH = ".github/workflows/mary-pre-check.yml";
export const ARTIFACTORY_REGISTRY = "https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/";

export const SEVERITIES = ["none", "info", "low", "moderate", "high", "critical"];
export const FINDING_SEVERITIES = ["info", "low", "moderate", "high", "critical"];
export const PASS_SEVERITIES = new Set(["none", "info", "low", "moderate"]);
export const TOP_KEYS = [
  "schema",
  "nonce",
  "repo",
  "pr",
  "base_sha",
  "head_sha",
  "status",
  "status_reason",
  "max_severity",
  "findings",
];
export const FINDING_KEYS = ["id", "severity", "title"];

export const COLLECT_OUTPUT_KEYS = ["call_mary", "reason", "pr_number", "base_sha", "head_sha", "collect_notes"];
