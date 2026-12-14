import workiva from "@workiva/eslint-config";
import typeIntegrity from "@workiva/eslint-plugin-type-integrity";
import importX from "eslint-plugin-import-x";
import noEnums from "./eslint-rules/no-enums.mjs";

export default [
  ...workiva(),
  {
    files: ["**/*.ts", "**/*.tsx"],
    plugins: { "import-x": importX, local: { rules: { "no-enums": noEnums } }, "type-integrity": typeIntegrity },
    rules: {
      "import-x/no-relative-packages": "error",
      "local/no-enums": "error",
      "no-restricted-imports": ["error", { paths: [{ name: "@workiva/grc-logger", message: "Use the shared logger." }] }],
      "no-restricted-syntax": ["error", { selector: "CallExpression[callee.name='notify'] > Literal", message: "Pass a message key, not a literal." }],
    },
  },
];
