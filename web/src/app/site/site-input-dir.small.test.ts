import path from "node:path";
import { describe, expect, test } from "vitest";
import { resolveSiteInputDir } from "./site-input-dir";

const repositoryRoot = path.resolve("repository-root");

describe("resolveSiteInputDir", () => {
  test("uses the directory SLW_SITE_INPUT_DIR names", () => {
    const inputDir = resolveSiteInputDir(
      { SLW_SITE_INPUT_DIR: "elsewhere" },
      repositoryRoot,
    );

    expect(inputDir).toBe(path.resolve("elsewhere"));
  });

  test.each([
    ["unset", {}],
    ["empty", { SLW_SITE_INPUT_DIR: "" }],
  ])(
    "uses out at the repository root when SLW_SITE_INPUT_DIR is %s",
    (_state, env) => {
      expect(resolveSiteInputDir(env, repositoryRoot)).toBe(
        path.join(repositoryRoot, "out"),
      );
    },
  );
});
