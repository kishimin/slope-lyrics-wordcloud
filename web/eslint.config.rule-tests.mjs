import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";
import { ESLint, RuleTester } from "eslint";
import tseslint from "typescript-eslint";
import limitPropsKeys from "./eslint-rules/limit-props-keys.mjs";
import noRawPageOperationsInE2e from "./eslint-rules/no-raw-page-operations-in-e2e.mjs";
import preferNamedExportsInUtils from "./eslint-rules/prefer-named-exports-in-utils.mjs";
import preferObjectDerivedUnion from "./eslint-rules/prefer-object-derived-union.mjs";
import requireE2eFixtureImport from "./eslint-rules/require-e2e-fixture-import.mjs";
import requireE2eLocatorFunctions from "./eslint-rules/require-e2e-locator-functions.mjs";
import requireE2ePageFixture from "./eslint-rules/require-e2e-page-fixture.mjs";
import requireE2ePageObjectMethodReferences from "./eslint-rules/require-e2e-page-object-method-references.mjs";
import requireE2eTestDirectory from "./eslint-rules/require-e2e-test-directory.mjs";

// The rules were copied from Zipnami (commit 735a6ea), where these tests also
// come from. They run with `bun run test:eslint`, because a rule that no test
// exercises could stop reporting without anyone noticing.
const webRoot = import.meta.dirname;

// Rule behavior is verified through RuleTester rather than the project config,
// because the config lints with type information and would reject a fixture
// path that has no file on disk. Wiring, which rule is enabled for which path,
// is asserted separately below against the real config.
const ruleTester = new RuleTester({
  languageOptions: {
    parser: tseslint.parser,
    ecmaVersion: 2022,
    sourceType: "module",
    parserOptions: { ecmaFeatures: { jsx: true } },
  },
});

const run = (name, rule, cases) => {
  test(name, () => {
    ruleTester.run(name, rule, cases);
  });
};

run("limit-props-keys", limitPropsKeys, {
  valid: [
    {
      filename: "src/features/viewer/components/UnitContent.tsx",
      code: `type UnitContentProps = {
  frequency: string;
  wordcloudSrc: string;
  onSelect: (index: number) => void;
  isLoading: boolean;
  emptyLabel: string;
};`,
    },
    {
      // Only Props definitions are limited; other shapes may be wider.
      filename: "src/schemas/frequency.schema.ts",
      code: `type Stats = {
  songs: number;
  tokens: number;
  types: number;
  missing: number;
  words: number;
  units: number;
};`,
    },
  ],
  invalid: [
    {
      filename: "src/features/viewer/components/UnitContent.tsx",
      code: `type UnitContentProps = {
  frequency: string;
  wordcloudSrc: string;
  onSelect: (index: number) => void;
  isLoading: boolean;
  emptyLabel: string;
  headingLevel: number;
};`,
      errors: [{ messageId: "tooManyKeys" }],
    },
    {
      filename: "src/features/viewer/components/IndexPage.tsx",
      code: `interface IndexPageProps {
  units: string[];
  maximumUnits: number;
  onSelect: (index: number) => void;
  onClear: () => void;
  isExpanded: boolean;
  emptyLabel: string;
}`,
      errors: [{ messageId: "tooManyKeys" }],
    },
  ],
});

run("prefer-named-exports-in-utils", preferNamedExportsInUtils, {
  valid: [
    {
      filename: "src/utils/format-count.ts",
      code: `export const formatCount = (count) => String(count);`,
    },
    {
      // Files outside utils/ keep their own export convention.
      filename: "src/app/site/render-site.tsx",
      code: "const renderSite = () => null;\nexport default renderSite;",
    },
  ],
  invalid: [
    {
      filename: "src/utils/format-count.ts",
      code: `const formatCount = (count) => String(count);
export default formatCount;`,
      errors: [{ messageId: "namedExport" }],
    },
  ],
});

run("prefer-object-derived-union", preferObjectDerivedUnion, {
  valid: [
    {
      filename: "src/schemas/unit-kind.ts",
      code: `export const unitKinds = {
  song: "song",
  group: "group",
} as const;

export type UnitKind = (typeof unitKinds)[keyof typeof unitKinds];`,
    },
    {
      // A discriminated union of object shapes is not a string literal union.
      filename: "src/schemas/unit-source.ts",
      code: `type UnitSource =
  | { wordcloud: "none" }
  | { wordcloud: "png"; file: string };`,
    },
  ],
  invalid: [
    {
      filename: "src/schemas/unit-kind.ts",
      code: `type UnitKind = "song" | "generation" | "release" | "year" | "group";`,
      errors: [{ messageId: "preferObjectDerivedUnion" }],
    },
  ],
});

run("require-e2e-test-directory", requireE2eTestDirectory, {
  valid: [
    {
      filename: "e2e/tests/viewer.test.ts",
      code: "export {};",
    },
    {
      filename: "e2e/specs/viewer.test.ts",
      code: "export {};",
    },
    {
      // The tests that run only against a deployed site live in a directory
      // of their own, away from the one a local preview runs.
      filename: "e2e/production/viewer.test.ts",
      code: "export {};",
    },
    {
      // Acceptance tests sit directly under the protected acceptance/ root.
      filename: "acceptance/viewer.test.ts",
      code: "export {};",
    },
    {
      // Page Objects are not test files.
      filename: "e2e/pages/viewer-page.ts",
      code: "export {};",
    },
    {
      // Outside a browser test directory the rule does not apply.
      filename: "src/app/site/render-site.small.test.tsx",
      code: "export {};",
    },
  ],
  invalid: [
    {
      filename: "e2e/pages/viewer.test.ts",
      code: "export {};",
      errors: [{ messageId: "directory" }],
    },
    {
      filename: "e2e/fixtures/viewer.test.ts",
      code: "export {};",
      errors: [{ messageId: "directory" }],
    },
    {
      // A directory that only starts with "production" is not it.
      filename: "e2e/productionx/viewer.test.ts",
      code: "export {};",
      errors: [{ messageId: "directory" }],
    },
  ],
});

run("require-e2e-fixture-import", requireE2eFixtureImport, {
  valid: [
    {
      filename: "e2e/tests/viewer.test.ts",
      code: 'import { test } from "../fixtures";',
    },
    {
      filename: "e2e/tests/viewer.test.ts",
      code: 'import { test } from "../fixtures.ts";',
    },
    {
      // Importing anything other than `test` is unrestricted.
      filename: "e2e/tests/viewer.test.ts",
      code: 'import { expect } from "@playwright/test";',
    },
    {
      // A test of another runner has no Playwright fixture to import; the
      // exemption names each runner exactly.
      filename: "acceptance/viewer.test.ts",
      code: 'import { test } from "vitest";',
    },
    {
      filename: "acceptance/viewer.test.ts",
      code: 'import { describe, expect, test } from "bun:test";',
    },
    {
      filename: "acceptance/viewer.test.ts",
      code: 'import { describe, expect, test } from "@jest/globals";',
    },
  ],
  invalid: [
    {
      // The Jest exemption names @jest/globals exactly. A near miss in a
      // Playwright test must still be reported, not waved through.
      filename: "acceptance/viewer.test.ts",
      code: 'import { test } from "@jest/global";',
      errors: [{ messageId: "directImport" }],
    },
    {
      filename: "e2e/tests/viewer.test.ts",
      code: 'import { test } from "@playwright/test";',
      errors: [{ messageId: "directImport" }],
    },
    {
      filename: "acceptance/viewer.test.ts",
      code: 'import { test } from "@playwright/test";',
      errors: [{ messageId: "directImport" }],
    },
    {
      // The exemption is positive proof of a known runner, not "anything that
      // isn't @playwright/test": otherwise a typo'd fixture path or an
      // accidental node:test import in a Playwright test would stop being
      // caught.
      filename: "e2e/tests/viewer.test.ts",
      code: 'import { test } from "node:test";',
      errors: [{ messageId: "directImport" }],
    },
  ],
});

run("no-raw-page-operations-in-e2e", noRawPageOperationsInE2e, {
  valid: [
    {
      filename: "e2e/tests/viewer.test.ts",
      code: `test("opens the index", async ({ viewerPage }) => {
  await viewerPage.navigate("/index.html");
});`,
    },
    {
      // Page Objects are exactly where raw page operations belong.
      filename: "e2e/pages/viewer-page.ts",
      code: `export const viewerPage = (page) => {
  const navigate = () => page.goto("/");
  return { navigate };
};`,
    },
  ],
  invalid: [
    {
      filename: "e2e/tests/viewer.test.ts",
      code: `test("opens the index", async ({ page }) => {
  await page.goto("/");
});`,
      errors: [{ messageId: "rawOperation" }],
    },
    {
      // Only the locator call is reported: the chained .click() hangs off a
      // call expression rather than the `page` identifier, so one report per
      // entry point into the page is what this rule produces.
      filename: "e2e/tests/viewer.test.ts",
      code: `test("opens a unit", async ({ page }) => {
  await page.getByRole("link").click();
});`,
      errors: [{ messageId: "rawOperation" }],
    },
  ],
});

run("require-e2e-page-fixture", requireE2ePageFixture, {
  valid: [
    {
      filename: "e2e/tests/viewer.test.ts",
      code: `test("opens the index", async ({ viewerPage }) => {
  await viewerPage.navigate("/index.html");
});`,
    },
    {
      // A planned but unimplemented test has no Page Object yet.
      filename: "e2e/tests/viewer.test.ts",
      code: 'test.skip("opens the index", async ({ page }) => {});',
    },
    {
      // A test that imports `test` from another runner never receives a
      // Playwright Page Object fixture, so the rule must not ask for one.
      filename: "acceptance/viewer.test.ts",
      code: 'import { test } from "vitest";\n\ntest("documents the source", () => {});',
    },
    {
      filename: "acceptance/viewer.test.ts",
      code: 'import { test } from "bun:test";\n\ntest("checks a gate", () => {});',
    },
    {
      filename: "acceptance/viewer.test.ts",
      code: 'import { test } from "@jest/globals";\n\ntest("shows the screen", () => {});',
    },
  ],
  invalid: [
    {
      filename: "e2e/tests/viewer.test.ts",
      code: 'test("opens the index", async ({ page }) => {});',
      errors: [{ messageId: "pageFixture" }],
    },
    {
      filename: "e2e/tests/viewer.test.ts",
      code: 'test("opens the index", async () => {});',
      errors: [{ messageId: "pageFixture" }],
    },
    {
      // A file with no import at all keeps reporting.
      filename: "acceptance/viewer.test.ts",
      code: 'test("opens the index", async () => {});',
      errors: [{ messageId: "pageFixture" }],
    },
  ],
});

run("require-e2e-locator-functions", requireE2eLocatorFunctions, {
  valid: [
    {
      filename: "e2e/pages/viewer-page.ts",
      code: `export const viewerPage = (page) => {
  const unitLink = () => page.getByRole("link", { name: /ダミー/ });
  return { unitLink };
};`,
    },
  ],
  invalid: [
    {
      filename: "e2e/pages/viewer-page.ts",
      code: 'const unitLink = page.getByRole("link");',
      errors: [{ messageId: "locator" }],
    },
  ],
});

run(
  "require-e2e-page-object-method-references",
  requireE2ePageObjectMethodReferences,
  {
    valid: [
      {
        filename: "e2e/pages/viewer-page.ts",
        code: `export const viewerPage = (page) => {
  const navigate = () => page.goto("/");
  const mainHeading = () => page.getByRole("heading");
  return { navigate, mainHeading };
};`,
      },
    ],
    invalid: [
      {
        filename: "e2e/pages/viewer-page.ts",
        code: `export const viewerPage = (page) => {
  return {
    navigate: () => page.goto("/"),
  };
};`,
        errors: [{ messageId: "method" }],
      },
    ],
  },
);

// Wiring: the rules above only protect the repository if the real config
// enables them for the right paths. calculateConfigForFile resolves the config
// without parsing, so it works for paths that have no file yet.
const eslint = new ESLint({
  cwd: webRoot,
  overrideConfigFile: path.join(webRoot, "eslint.config.mjs"),
});

const assertRuleEnabled = async (filePath, ruleId) => {
  const config = await eslint.calculateConfigForFile(filePath);
  const severity = config.rules[ruleId]?.[0];
  assert.equal(
    severity,
    2,
    `${ruleId} must be an error for ${filePath}, got ${JSON.stringify(severity)}`,
  );
};

test("the config enables the rules for source files", async () => {
  await assertRuleEnabled(
    "src/features/viewer/components/UnitContent.tsx",
    "local/limit-props-keys",
  );
  await assertRuleEnabled(
    "src/utils/format-count.ts",
    "local/prefer-named-exports-in-utils",
  );
  await assertRuleEnabled(
    "src/schemas/unit-kind.ts",
    "local/prefer-object-derived-union",
  );
});

test("the config enables the browser test rules for the tests", async () => {
  for (const ruleId of [
    "local/require-e2e-test-directory",
    "local/require-e2e-fixture-import",
    "local/no-raw-page-operations-in-e2e",
    "local/require-e2e-page-fixture",
  ]) {
    await assertRuleEnabled("e2e/tests/viewer.test.ts", ruleId);
  }
});

test("the config enables the Page Object rules for the Page Objects", async () => {
  for (const ruleId of [
    "local/require-e2e-locator-functions",
    "local/require-e2e-page-object-method-references",
  ]) {
    await assertRuleEnabled("e2e/pages/viewer-page.ts", ruleId);
  }
});
