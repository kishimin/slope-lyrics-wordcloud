import path from "node:path";
import { writeSampleInput } from "../src/tests/sample-input.ts";

// For CI, which builds the site without an analysis output: writes the dummy
// build input to the directory given as the first argument.
const target = process.argv.at(2);

if (target === undefined) {
  process.stderr.write("error: give the directory to write the input to\n");
  process.exitCode = 1;
} else {
  await writeSampleInput(path.resolve(target));
}
