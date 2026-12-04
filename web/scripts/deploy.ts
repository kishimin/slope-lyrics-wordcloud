import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { checkAccessGate } from "../src/app/deploy/access-gate.ts";
import { readDeploySettings } from "../src/app/deploy/deploy-settings.ts";

// Kept thin on purpose: what decides whether to deploy is in src/app/deploy,
// where it is tested. This file only runs the steps in order and stops at the
// first one that says no, so that wrangler is never reached on a closed gate.
const webRoot = path.resolve(import.meta.dirname, "..");
const DIST_DIRECTORY = "dist";

const fail = (message: string): void => {
  process.stderr.write(`error: ${message}\n`);
  process.exitCode = 1;
};

const settings = readDeploySettings(process.env);
if (!settings.ok) {
  // Before any request: without these settings nothing may be asked of
  // Cloudflare. Only the names are printed, never the values.
  fail(`set ${settings.missing.join(", ")} before deploying`);
} else {
  const gate = await checkAccessGate(settings.settings, fetch);
  if (!gate.closed) {
    fail(`the deploy gate is closed: ${gate.reason}`);
  } else if (!existsSync(path.join(webRoot, DIST_DIRECTORY))) {
    fail("web/dist does not exist; run `bun run build` first");
  } else {
    // The environment is passed on as it is: wrangler reads the API token and
    // the account ID, and the base URL when a stand-in API is used.
    const wrangler = spawnSync(
      process.execPath,
      [
        "x",
        "wrangler",
        "pages",
        "deploy",
        DIST_DIRECTORY,
        "--project-name",
        settings.settings.project,
      ],
      { cwd: webRoot, env: process.env, stdio: "inherit" },
    );
    process.exitCode = wrangler.status ?? 1;
  }
}
