import path from "node:path";
import { buildSite } from "../src/app/site/build-site.ts";
import { resolveSiteInputDir } from "../src/app/site/site-input-dir.ts";

// Kept thin on purpose: everything it does is in src/app/site, where it is
// tested. This file only says where the directories are and how to report.
const webRoot = path.resolve(import.meta.dirname, "..");
const repositoryRoot = path.resolve(webRoot, "..");

try {
  const units = await buildSite({
    inputDir: resolveSiteInputDir(process.env, repositoryRoot),
    outputDir: path.join(webRoot, "dist"),
  });
  process.stdout.write(`units=${String(units)}\n`);
} catch (error) {
  // Only the message: it names the file and the problem, never the content.
  const message = error instanceof Error ? error.message : "build failed";
  process.stderr.write(`error: ${message}\n`);
  process.exitCode = 1;
}
