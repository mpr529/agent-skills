// Change the daily caps only here.
export const MAX_CALLS_PER_PR_PER_UTC_DAY = 6;
export const MAX_CALLS_PER_REPO_PER_UTC_DAY = 60;

export const DEBOUNCE_MS = 180_000;
export const SPOOF_RELIST_MS = 5_000;
export const TURN_TIMEOUT_MS = 15 * 60 * 1000;
export const TURN_POLL_MS = 5_000;
// Keep the worker's ask timeout-minutes above this plus TURN_TIMEOUT_MS plus setup.
export const DELIVERY_TIMEOUT_MS = 15 * 60 * 1000;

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
export const CHECK_NAME = "Mary Infosec Review";
export const WORKFLOW_FILE = "mary-pre-check.yml";
export const WORKFLOW_PATH = ".github/workflows/mary-pre-check.yml";
export const WORKER_WORKFLOW_FILE = "mary-pre-check-worker.yml";
export const WORKER_WORKFLOW_PATH = ".github/workflows/mary-pre-check-worker.yml";
export const WORKER_ACTOR = "github-actions[bot]";
export const WORKER_POLL_MS = 15_000;
export const WORKER_TIMEOUT_MS = 80 * 60 * 1000;
export const WORKER_RUN_NAME_RE = /^Mary worker pr=([0-9]+|none) head=[0-9a-f]{40} entry=[0-9]+$/;
export const VERIFY_ANNOTATION_TITLE = "Mary verify";
export const ARTIFACTORY_REGISTRY = "https://workivaeast.jfrog.io/workivaeast/api/npm/npm-prod/";

export const SEVERITIES = ["none", "info", "low", "moderate", "high", "critical"];
export const FINDING_SEVERITIES = ["info", "low", "moderate", "high", "critical"];
export const PASS_SEVERITIES = new Set(["none", "info", "low", "moderate"]);
// The PR check is stricter than the verdict outcome: moderate passes the release guard but is red here.
export const GREEN_SEVERITIES = new Set(["none", "info", "low"]);
export const DETERMINATION_REASONS = new Set(["pass", "severity_high", "severity_critical"]);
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
