import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { buildSite } from "../src/app/site/build-site.ts";
import { writeSampleInput } from "../src/tests/sample-input.ts";

// The browser test builds its own site from dummy units into .e2e-dist, not
// web/dist: a deploy right after the test run must never publish dummy pages.
const webRoot = path.resolve(import.meta.dirname, "..");
const inputDir = await mkdtemp(path.join(tmpdir(), "slw-e2e-input-"));

try {
  await writeSampleInput(inputDir);
  await buildSite({ inputDir, outputDir: path.join(webRoot, ".e2e-dist") });
} finally {
  await rm(inputDir, { recursive: true, force: true });
}
