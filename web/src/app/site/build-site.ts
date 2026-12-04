import {
  copyFile,
  mkdir,
  mkdtemp,
  rename,
  rm,
  writeFile,
} from "node:fs/promises";
import path from "node:path";
import { wordcloudFile } from "../../lib/site-paths";
import { readSiteInput } from "./read-site-input";
import type { UnitSource } from "./read-site-input";
import { renderSite } from "./render-site";
import type { SiteFile } from "./render-site";

/** Where the build reads from and where it publishes to. */
export interface BuildSiteOptions {
  inputDir: string;
  outputDir: string;
}

const toPath = (root: string, relativePath: string): string =>
  path.join(root, ...relativePath.split("/"));

const writeInto = async (
  root: string,
  relativePath: string,
  write: (target: string) => Promise<void>,
): Promise<void> => {
  const target = toPath(root, relativePath);
  await mkdir(path.dirname(target), { recursive: true });
  await write(target);
};

const writeSiteFiles = async (
  root: string,
  pages: readonly SiteFile[],
  units: readonly UnitSource[],
): Promise<void> => {
  for (const { file, html } of pages) {
    await writeInto(root, file, (target) => writeFile(target, html, "utf8"));
  }
  // A copy, not a re-encoding: the page must show the same bytes the analysis
  // wrote.
  for (const { frequency, wordcloudFile: source } of units) {
    if (source === null) continue;
    await writeInto(root, wordcloudFile(frequency.unit), (target) =>
      copyFile(source, target),
    );
  }
};

/**
 * Builds the site from a build input and publishes it to the output directory.
 * Everything is written to a staging directory next to the output and moved
 * into place only when it is complete, so a failure leaves the earlier output
 * as it was.
 * @param {BuildSiteOptions} options - The input and output directories.
 * @returns {Promise<number>} The number of units built.
 * @throws {Error} When the input is empty or malformed, or a file cannot be written.
 */
export const buildSite = async ({
  inputDir,
  outputDir,
}: BuildSiteOptions): Promise<number> => {
  // Reading and rendering come first: an input the build refuses must not
  // leave even an empty staging directory behind.
  const units = await readSiteInput(inputDir);
  const pages = renderSite(units);

  const parent = path.dirname(outputDir);
  await mkdir(parent, { recursive: true });
  const stagingDir = await mkdtemp(
    path.join(parent, `.${path.basename(outputDir)}-staging-`),
  );
  try {
    await writeSiteFiles(stagingDir, pages, units);
    await rm(outputDir, { recursive: true, force: true });
    await rename(stagingDir, outputDir);
  } catch (error) {
    await rm(stagingDir, { recursive: true, force: true });
    throw error;
  }

  return units.length;
};
