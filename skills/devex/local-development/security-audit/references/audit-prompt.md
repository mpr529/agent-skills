could you do a security+1 audit on PR {PR_REF} using these steps:
Agentic Security+1 Audit

Fetch the diff (get_pr_diff) and changed files (get_files)
Fetch PR comments (get_comments) and look for a comment containing "Security Audit Results" or "Raven". If found, extract all :x: findings and treat them as required audit items — each must be explicitly addressed (pass or fail with file/line evidence) in the output.
Run a multi-domain security audit covering:
:lock: Cryptographic hashing — verify algorithms (SHA-512 for secrets, bcrypt/scrypt for passwords), check for constant-time comparison, flag MD5/SHA-1/unsalted hashes
:key: Secrets & credentials — hardcoded tokens, API keys, passwords, connection strings in code or config
:shield: Auth & access control — changes to auth logic, permission checks, security filters. For HTTP security headers, specifically check:
Content-Security-Policy: no unsafe-inline or unsafe-eval, directives (default-src, connect-src, script-src, img-src, style-src, font-src) follow Workiva CSP requirements
X-Content-Type-Options: must be set to nosniff (prevents XSS via content sniffing)
Cache-Control: verify sensitive responses are not cached (no-store for auth/PII endpoints)

:package: Aviary / scan exclusions — if aviary.yaml is modified, verify exclusions are scoped appropriately (test files, vendored deps) and not overly broad
:warning: Infrastructure & IAM — CloudFormation, workiva.yml, IAM roles, S3 bucket policies, ingress rules. For S3 buckets in CloudFormation, specifically verify:
BucketEncryption is defined and uses aws:kms (not SSE-S3 default)
KMSMasterKeyID references a real KMS key ARN
StorageClass includes encrypted: true (required for helm chart storage classes)

:link: Supply chain — new external dependencies, container images, registry changes
:page_facing_up: CI scripts and workflows — credential exposure in CI, unsafe pull_request_target usage. Also audit every script a workflow runs, not only workflow YAML: for each added line, check whether model-, PR- or comment-controlled values (file names, line numbers, titles, bodies, branch names, model output) reach logs (stderr, stdout, echo, GITHUB_STEP_SUMMARY, `::` workflow commands), shell arguments, file paths, or dynamic code execution. A newline in an unsanitized logged value can inject a workflow command. `sinks.json` lists the candidate lines; give each a pass or fail

Read relevant full files (get_repo_file) for any finding that needs surrounding context
Post a threaded reply on the original message with the complete audit results — formatted like the audits I did at the top of this thread, with a per-category verdict and specific file/line citations

4. Output format (posted as threaded reply)
