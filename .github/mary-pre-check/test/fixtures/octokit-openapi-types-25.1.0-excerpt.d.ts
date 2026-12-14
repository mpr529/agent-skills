// Minimal excerpt modeled on @octokit/openapi-types@25.1.0
// (node_modules/.pnpm/@octokit+openapi-types@25.1.0/node_modules/@octokit/openapi-types/types.d.ts),
// where GitHub's OpenAPI schema includes the bare word ARTIFACTORY in type docs / enums.
export interface components {
  schemas: {
    "package-registry-type":
      | "DOCKER"
      | "ARTIFACTORY"
      | "NPM"
      | "MAVEN";
    /** @description Supports JFrog ARTIFACTORY and other enterprise package registries. */
    "registry-config": {
      type: components["schemas"]["package-registry-type"];
    };
  };
}
