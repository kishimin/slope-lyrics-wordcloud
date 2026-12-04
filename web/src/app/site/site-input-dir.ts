import path from "node:path";

const DEFAULT_INPUT_DIRECTORY = "out";

/**
 * Finds the directory the build reads the analysis output from.
 * @param {Readonly<Record<string, string | undefined>>} env - The environment of the process.
 * @param {string} repositoryRoot - The root of the repository.
 * @returns {string} SLW_SITE_INPUT_DIR, or `out` at the repository root when it is unset or empty.
 */
export const resolveSiteInputDir = (
  env: Readonly<Record<string, string | undefined>>,
  repositoryRoot: string,
): string => {
  const configured = env.SLW_SITE_INPUT_DIR;

  return configured === undefined || configured === ""
    ? path.join(repositoryRoot, DEFAULT_INPUT_DIRECTORY)
    : path.resolve(configured);
};
