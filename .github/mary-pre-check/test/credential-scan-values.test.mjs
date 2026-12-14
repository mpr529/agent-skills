import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { scanTarArchive } from "../lib/credential-scan.mjs";
import { packFiles } from "../lib/tar.mjs";
import { collectScanSecrets } from "../verify-tarballs.mjs";
import { tempDir } from "./helpers.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VERIFY_TARBALLS_PATH = path.resolve(HERE, "../verify-tarballs.mjs");
const OCTOKIT_FIXTURE = fs.readFileSync(
  path.join(HERE, "fixtures/octokit-openapi-types-25.1.0-excerpt.d.ts"),
);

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
    assert.equal(scanTarArchive(archive, fakeHome, [user, pass, `${user}:${pass}`]), null);
  });

  it("catches planted secret value as raw in a deep .d.ts without printing matched bytes", () => {
    const entry = "node_modules/.pnpm/pkg@1.0.0/node_modules/pkg/dist/types.d.ts";
    const archive = packFiles([{ name: entry, data: Buffer.from(`// leaked: ${pass}\n`) }]);
    const dir = tempDir();
    const tarPath = path.join(dir, "raw.tar");
    fs.writeFileSync(tarPath, archive);

    const run = spawnSync(process.execPath, [VERIFY_TARBALLS_PATH, "--scan-tar", tarPath], {
      env: {
        HOME: fakeHome,
        PATH: process.env.PATH,
        ARTIFACTORY_PRO_USER: user,
        ARTIFACTORY_PRO_PASS: pass,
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
      const finding = scanTarArchive(archive, fakeHome, [user, pass, `${user}:${pass}`]);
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
    assert.deepEqual(scanTarArchive(archive, fakeHome, ["valid-long-secret-1234", "short77"]), {
      code: "tar_credentials",
      rule: "short_secret_value",
      entry: "<scanner>",
    });
  });

  it("catches all non-JWT R3 credential-shape patterns inside node_modules", () => {
    const secrets = ["unrelated-ci-secret-12345"];
    const shapes = [
      { rule: "npm_auth", sample: "_auth=YWJjZGVmZ2hpamts" },
      { rule: "auth_token", sample: "_authToken=tok_1234567890" },
      { rule: "auth_token", sample: "//workivaeast.jfrog.io/artifactory/:_authToken" },
      { rule: "npm_password", sample: "_password=c2VjcmV0" },
      { rule: "jfrog_api_key", sample: `AKCp${"A1b2C3d4".repeat(9)}` },
      { rule: "jfrog_ref_token", sample: `cmVmdGtu${"OjAxOjIx".repeat(7)}` },
    ];
    for (const tc of shapes) {
      const entry = "node_modules/pkg/deep/file.d.ts";
      const archive = packFiles([{ name: entry, data: Buffer.from(tc.sample) }]);
      assert.deepEqual(scanTarArchive(archive, fakeHome, secrets), {
        code: "tar_credentials",
        rule: tc.rule,
        entry,
      }, tc.rule);
    }
  });

  it("scopes the JWT-shape rule outside node_modules and to rc/env files inside node_modules, while R1 still catches real values everywhere", () => {
    const secrets = ["unrelated-ci-secret-12345"];
    const syntheticJwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJzeW50aGV0aWMtdGVzdCJ9.synthetic_sig_value_01";

    // (a) synthetic JWT in a node_modules test file does not fail
    const nmTestEntry = "node_modules/.pnpm/example@1.0.0/node_modules/example/src/tests/sample.test.ts";
    assert.equal(
      scanTarArchive(packFiles([{ name: nmTestEntry, data: Buffer.from(`const sample = "${syntheticJwt}";\n`) }]), fakeHome, secrets),
      null,
    );

    // (b) same string outside node_modules fails with rule=jwt
    const nonNmEntry = "config/token.txt";
    assert.deepEqual(
      scanTarArchive(packFiles([{ name: nonNmEntry, data: Buffer.from(syntheticJwt) }]), fakeHome, secrets),
      { code: "tar_credentials", rule: "jwt", entry: nonNmEntry },
    );

    // (c) same string in node_modules/somepkg/.npmrc and a *.env file under node_modules fails
    const nmNpmrc = "node_modules/somepkg/.npmrc";
    assert.deepEqual(
      scanTarArchive(packFiles([{ name: nmNpmrc, data: Buffer.from(syntheticJwt) }]), fakeHome, secrets),
      { code: "tar_credentials", rule: "npmrc_entry", entry: nmNpmrc },
    );
    const nmEnv = "node_modules/somepkg/local.env";
    assert.deepEqual(
      scanTarArchive(packFiles([{ name: nmEnv, data: Buffer.from(`TOKEN=${syntheticJwt}\n`) }]), fakeHome, secrets),
      { code: "tar_credentials", rule: "jwt", entry: nmEnv },
    );

    // (d) a real credential value from the R1 set inside a node_modules test file still fails via secret_value
    assert.deepEqual(
      scanTarArchive(packFiles([{ name: nmTestEntry, data: Buffer.from(`const leaked = "${syntheticJwt}";\n`) }]), fakeHome, [syntheticJwt]),
      { code: "tar_credentials", rule: "secret_value", entry: nmTestEntry },
    );
  });

  it("keeps bare-word ARTIFACTORY outside node_modules and in rc/env files inside node_modules", () => {
    const secrets = ["unrelated-ci-secret-12345"];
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
