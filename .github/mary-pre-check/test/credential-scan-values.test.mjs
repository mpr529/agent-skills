import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { scanBytes, scanTarArchive, validateSecretValues } from "../lib/credential-scan.mjs";
import { packFiles } from "../lib/tar.mjs";
import { collectScanSecretContext, collectScanSecrets } from "../verify-tarballs.mjs";
import { tempDir } from "./helpers.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VERIFY_TARBALLS_PATH = path.resolve(HERE, "../verify-tarballs.mjs");
const OCTOKIT_FIXTURE = fs.readFileSync(
  path.join(HERE, "fixtures/octokit-openapi-types-25.1.0-excerpt.d.ts"),
);

function testSecretCtx(values) {
  return { values, hasArtifactoryPass: true, hasUserconfigAuth: true };
}

describe("credential scan Option 1+ (real secret values + scoped bare ARTIFACTORY)", () => {
  const fakeHome = "/home/runner-opt1";
  const user = "svc-artifactory-ci";
  const pass = "oidc+token/with=special\"chars\\987654321";
  const userPassB64 = Buffer.from(`${user}:${pass}`, "utf8").toString("base64");
  const urlEncodedPass = encodeURIComponent(pass);
  const jsonEscapedPass = JSON.stringify(pass).slice(1, -1);

  it("passes @octokit/openapi-types@25.1.0 types.d.ts excerpt containing bare ARTIFACTORY", () => {
    const entry = "node_modules/.pnpm/@octokit+openapi-types@25.1.0/node_modules/@octokit/openapi-types/types.d.ts";
    const archive = packFiles([{ name: entry, data: OCTOKIT_FIXTURE }]);
    assert.equal(scanTarArchive(archive, fakeHome, testSecretCtx([user, pass, `${user}:${pass}`])), null);
  });

  it("catches planted secret value as raw in a deep .d.ts without printing matched bytes", () => {
    const entry = "node_modules/.pnpm/pkg@1.0.0/node_modules/pkg/dist/types.d.ts";
    const archive = packFiles([{ name: entry, data: Buffer.from(`// leaked: ${pass}\n`) }]);
    const dir = tempDir();
    const tarPath = path.join(dir, "raw.tar");
    const npmrcPath = path.join(dir, "user-npmrc");
    fs.writeFileSync(tarPath, archive);
    fs.writeFileSync(npmrcPath, `//example.invalid/:_authToken=npmrc-token-987654321\n`);

    const run = spawnSync(process.execPath, [VERIFY_TARBALLS_PATH, "--scan-tar", tarPath], {
      env: {
        HOME: fakeHome,
        PATH: process.env.PATH,
        ARTIFACTORY_PRO_USER: user,
        ARTIFACTORY_PRO_PASS: pass,
        NPM_CONFIG_USERCONFIG: npmrcPath,
      },
      encoding: "utf8",
    });
    assert.equal(run.status, 1);
    assert.equal(run.stderr.trim(), `tar_credentials rule=secret_value entry=${entry}`);
    assert.equal(run.stderr.includes(pass), false);
    assert.equal(run.stdout, "");
  });

  it("catches planted secret as base64 _auth (user:pass), URL-encoded, JSON-escaped, and inside node_modules/x/.npmrc", () => {
    const cases = [
      {
        label: "base64 user:pass (_auth form)",
        entry: "node_modules/pkg/dist/bundle.js",
        data: `const h = "Basic ${userPassB64}";`,
        expectedRule: "secret_value",
      },
      {
        label: "URL-encoded",
        entry: "node_modules/pkg/dist/url.txt",
        data: `https://example.invalid/?t=${urlEncodedPass}`,
        expectedRule: "secret_value",
      },
      {
        label: "JSON-escaped",
        entry: "node_modules/pkg/dist/meta.json",
        data: `{"k":"${jsonEscapedPass}"}`,
        expectedRule: "secret_value",
      },
      {
        label: "inside node_modules/x/.npmrc",
        entry: "node_modules/x/.npmrc",
        data: `//registry.invalid/:_auth=${userPassB64}`,
        expectedRule: "npmrc_entry",
      },
    ];
    for (const tc of cases) {
      const archive = packFiles([{ name: tc.entry, data: Buffer.from(tc.data) }]);
      const finding = scanTarArchive(archive, fakeHome, testSecretCtx([user, pass, `${user}:${pass}`]));
      assert.deepEqual(finding, { code: "tar_credentials", rule: tc.expectedRule, entry: tc.entry }, tc.label);
    }
  });

  it("fails closed when the secret value set is empty", () => {
    const archive = packFiles([{ name: "node_modules/pkg/index.js", data: Buffer.from("export const ok = 1;\n") }]);
    assert.deepEqual(scanTarArchive(archive, fakeHome, []), {
      code: "tar_credentials",
      rule: "empty_secret_set",
      entry: "<scanner>",
    });

    const dir = tempDir();
    const tarPath = path.join(dir, "clean.tar");
    fs.writeFileSync(tarPath, archive);
    const run = spawnSync(process.execPath, [VERIFY_TARBALLS_PATH, "--scan-tar", tarPath], {
      env: { HOME: fakeHome, PATH: process.env.PATH },
      encoding: "utf8",
    });
    assert.equal(run.status, 1);
    assert.equal(run.stderr.trim(), "tar_credentials rule=empty_secret_set entry=<scanner>");
  });

  it("fails closed when any secret value is under 8 characters", () => {
    const archive = packFiles([{ name: "node_modules/pkg/index.js", data: Buffer.from("export const ok = 1;\n") }]);
    assert.deepEqual(scanTarArchive(archive, fakeHome, testSecretCtx(["valid-long-secret-1234", "short77"])), {
      code: "tar_credentials",
      rule: "short_secret_value",
      entry: "<scanner>",
    });
  });

  it("enforces secret sources by default on bare array inputs (M296-4)", () => {
    const cleanArchive = packFiles([{ name: "node_modules/pkg/index.js", data: Buffer.from("export const ok = 1;\n") }]);
    assert.deepEqual(validateSecretValues(["unrelated-ci-secret-12345"]), {
      code: "tar_credentials",
      rule: "missing_required_secrets",
      entry: "<scanner>",
    });
    assert.deepEqual(scanTarArchive(cleanArchive, fakeHome, ["unrelated-ci-secret-12345"]), {
      code: "tar_credentials",
      rule: "missing_required_secrets",
      entry: "<scanner>",
    });
  });

  it("enforces R2 required secret sources (M295-1 & M296-1): empty/unset PASS, missing/unreadable userconfig, template-only value, and id-token-only all fail closed", () => {
    const cleanArchive = packFiles([{ name: "node_modules/pkg/index.js", data: Buffer.from("export const ok = 1;\n") }]);
    const dir = tempDir();
    const emptyNpmrc = path.join(dir, "empty-npmrc");
    const authNpmrc = path.join(dir, "auth-npmrc");
    const templateNpmrc = path.join(dir, "template-npmrc");
    const unreadableNpmrc = path.join(dir, "unreadable-npmrc");
    const missingNpmrc = path.join(dir, "does-not-exist-npmrc");
    fs.writeFileSync(emptyNpmrc, "registry=https://example.invalid/\n");
    fs.writeFileSync(authNpmrc, "//example.invalid/:_authToken=npmrc-token-987654321\n");
    fs.writeFileSync(templateNpmrc, "//example.invalid/:_authToken=${NPM_TOKEN}\n_auth=${NPM_AUTH}\n");
    fs.writeFileSync(unreadableNpmrc, "//example.invalid/:_authToken=npmrc-token-987654321\n");
    fs.chmodSync(unreadableNpmrc, 0o000);

    try {
      const failCases = [
        {
          label: "id-token only",
          env: { ACTIONS_ID_TOKEN_REQUEST_TOKEN: "oidc-request-token-123456" },
        },
        {
          label: "PRO_PASS without userconfig auth",
          env: { ARTIFACTORY_PRO_PASS: pass, NPM_CONFIG_USERCONFIG: emptyNpmrc },
        },
        {
          label: "PRO_PASS empty string",
          env: { ARTIFACTORY_PRO_PASS: "", NPM_CONFIG_USERCONFIG: authNpmrc },
        },
        {
          label: "PRO_PASS unset",
          env: { NPM_CONFIG_USERCONFIG: authNpmrc },
        },
        {
          label: "userconfig missing",
          env: { ARTIFACTORY_PRO_PASS: pass, NPM_CONFIG_USERCONFIG: missingNpmrc },
        },
        {
          label: "userconfig unreadable",
          env: { ARTIFACTORY_PRO_PASS: pass, NPM_CONFIG_USERCONFIG: unreadableNpmrc },
        },
        {
          label: "template-only userconfig value",
          env: { ARTIFACTORY_PRO_PASS: pass, NPM_CONFIG_USERCONFIG: templateNpmrc },
        },
      ];
      for (const tc of failCases) {
        const ctx = collectScanSecretContext(tc.env);
        assert.deepEqual(
          scanTarArchive(cleanArchive, fakeHome, ctx),
          { code: "tar_credentials", rule: "missing_required_secrets", entry: "<scanner>" },
          tc.label,
        );
      }

      const templateCtx = collectScanSecretContext({
        ARTIFACTORY_PRO_PASS: pass,
        NPM_CONFIG_USERCONFIG: templateNpmrc,
      });
      assert.equal(templateCtx.hasUserconfigAuth, false);
      assert.equal(templateCtx.values.includes("${NPM_TOKEN}"), false);
      assert.equal(templateCtx.values.includes("${NPM_AUTH}"), false);

      const bothPresent = collectScanSecretContext({
        ARTIFACTORY_PRO_PASS: pass,
        NPM_CONFIG_USERCONFIG: authNpmrc,
      });
      assert.equal(scanTarArchive(cleanArchive, fakeHome, bothPresent), null);
    } finally {
      fs.chmodSync(unreadableNpmrc, 0o600);
    }
  });

  it("applies M295-2 anchored/URL-prefixed/JFrog rules on every file and keeps loose/JWT rules scoped", () => {
    const secrets = testSecretCtx(["unrelated-ci-secret-12345"]);
    const nmDistEntry = "node_modules/example/dist/index.js";
    const nonNmEntry = "config/settings.txt";
    const nmNpmrc = "node_modules/somepkg/.npmrc";
    const nmEnv = "node_modules/somepkg/local.env";

    // (a) hono basic-auth line, JWT fixture, and ${NPM_TOKEN} templates pass inside node_modules
    const benignInNodeModules = [
      "var require_utils_basic_auth = __commonJS({ 'src/basic-auth.ts'(exports) {} });\n",
      'const sampleJwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJzeW50aGV0aWMtdGVzdCJ9.synthetic_sig_value_01";\n',
      "_authToken=${NPM_TOKEN}\n",
      "//workivaeast.jfrog.io/artifactory/api/npm/npm-prod/:_authToken=${NPM_TOKEN}\n",
    ];
    for (const sample of benignInNodeModules) {
      assert.equal(
        scanTarArchive(packFiles([{ name: nmDistEntry, data: Buffer.from(sample) }]), fakeHome, secrets),
        null,
        `expected pass in node_modules for: ${sample.trim()}`,
      );
    }

    // Every-file anchored/URL/JFrog rules fail inside node_modules
    const everyFileHits = [
      { rule: "npm_auth_line", sample: "_auth=YWJjZGVmZ2hpamts\n" },
      { rule: "npm_auth_line", sample: "  _authToken = tok_1234567890\n" },
      { rule: "npm_auth_line", sample: "//workivaeast.jfrog.io/artifactory/:_authToken=tok_1234567890\n" },
      { rule: "npm_auth_url", sample: "note: //workivaeast.jfrog.io/artifactory/:_authToken=tok_1234567890\n" },
      { rule: "jfrog_api_key", sample: `AKCp${"A1b2C3d4".repeat(9)}` },
      { rule: "jfrog_ref_token", sample: `cmVmdGtu${"OjAxOjIx".repeat(7)}` },
    ];
    for (const tc of everyFileHits) {
      assert.deepEqual(
        scanTarArchive(packFiles([{ name: nmDistEntry, data: Buffer.from(tc.sample) }]), fakeHome, secrets),
        { code: "tar_credentials", rule: tc.rule, entry: nmDistEntry },
        `every-file rule ${tc.rule} should fail in node_modules`,
      );
    }

    // (b) and (c) scoped loose/JWT rules still fail outside node_modules and in node_modules rc/env files
    const scopedShapes = [
      { rule: "npm_auth", sample: "var require_utils_basic_auth = 1;\n" },
      { rule: "auth_token", sample: "const x_authToken = 'short';\n" },
      { rule: "npm_password", sample: "const user_password = 'short';\n" },
      { rule: "jwt", sample: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJzeW50aGV0aWMtdGVzdCJ9.synthetic_sig_value_01" },
    ];
    for (const tc of scopedShapes) {
      assert.deepEqual(
        scanTarArchive(packFiles([{ name: nonNmEntry, data: Buffer.from(tc.sample) }]), fakeHome, secrets),
        { code: "tar_credentials", rule: tc.rule, entry: nonNmEntry },
        `outside node_modules should fail for ${tc.rule}`,
      );
      assert.deepEqual(
        scanTarArchive(packFiles([{ name: nmNpmrc, data: Buffer.from(tc.sample) }]), fakeHome, secrets),
        { code: "tar_credentials", rule: "npmrc_entry", entry: nmNpmrc },
        `node_modules .npmrc should fail for ${tc.rule}`,
      );
      assert.deepEqual(
        scanTarArchive(packFiles([{ name: nmEnv, data: Buffer.from(tc.sample) }]), fakeHome, secrets),
        { code: "tar_credentials", rule: tc.rule, entry: nmEnv },
        `node_modules *.env should fail for ${tc.rule}`,
      );
    }

    // (d) real R1 credential value in raw and base64 _auth form inside a node_modules dist file still fails via secret_value
    assert.deepEqual(
      scanTarArchive(packFiles([{ name: nmDistEntry, data: Buffer.from(`const s = ${JSON.stringify(pass)};\n`) }]), fakeHome, testSecretCtx([user, pass, `${user}:${pass}`])),
      { code: "tar_credentials", rule: "secret_value", entry: nmDistEntry },
    );
    assert.deepEqual(
      scanTarArchive(packFiles([{ name: nmDistEntry, data: Buffer.from(`const h = "Basic ${userPassB64}";\n`) }]), fakeHome, testSecretCtx([user, pass, `${user}:${pass}`])),
      { code: "tar_credentials", rule: "secret_value", entry: nmDistEntry },
    );
  });

  it("scans a 400 KB adversarial '//a/' repeated input in under 2 seconds (M296-2 ReDoS guard)", () => {
    const adversarial = Buffer.from("//a/".repeat(100_000));
    const start = performance.now();
    const hit = scanBytes(adversarial, fakeHome, { needles: ["unrelated-ci-secret-12345"], bareArtifactory: false });
    const elapsedMs = performance.now() - start;
    assert.equal(hit, null);
    assert.ok(elapsedMs < 2000, `adversarial scan took ${elapsedMs.toFixed(1)}ms (expected < 2000ms)`);
  });

  it("keeps bare-word ARTIFACTORY outside node_modules and in rc/env files inside node_modules", () => {
    const secrets = testSecretCtx(["unrelated-ci-secret-12345"]);
    for (const entry of [
      "config/settings.txt",
      "node_modules/pkg/.yarnrc.yml",
      "node_modules/pkg/.pnpmrc",
      "node_modules/pkg/prod.env",
      "node_modules/pkg/.env",
    ]) {
      const archive = packFiles([{ name: entry, data: Buffer.from("ARTIFACTORY_URL=https://example.invalid\n") }]);
      assert.deepEqual(scanTarArchive(archive, fakeHome, secrets), {
        code: "tar_credentials",
        rule: "artifactory",
        entry,
      }, entry);
    }
  });

  it("collectScanSecrets reads env tokens and npmrc _auth/_authToken without writing to disk", () => {
    const dir = tempDir();
    const npmrc = path.join(dir, "user-npmrc");
    const npmToken = "npmrc-bearer-token-987654";
    fs.writeFileSync(npmrc, `registry=https://example.invalid/\n//example.invalid/:_authToken=${npmToken}\n`);
    const found = collectScanSecrets({
      ARTIFACTORY_PRO_USER: user,
      ARTIFACTORY_PRO_PASS: pass,
      ACTIONS_ID_TOKEN_REQUEST_TOKEN: "oidc-request-token-123456",
      GITHUB_TOKEN: "ghs_github_token_123456",
      NPM_CONFIG_USERCONFIG: npmrc,
    });
    assert.ok(found.includes(user));
    assert.ok(found.includes(pass));
    assert.ok(found.includes(`${user}:${pass}`));
    assert.ok(found.includes("oidc-request-token-123456"));
    assert.ok(found.includes("ghs_github_token_123456"));
    assert.ok(found.includes(npmToken));
  });
});
