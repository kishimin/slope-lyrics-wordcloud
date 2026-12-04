import { mkdir, readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { describe, expect, test } from "vitest";
import { dummyFrequency, dummyUnit } from "../../tests/frequency-fixtures";
import {
  DUMMY_PNG,
  useWorkDir,
  writeFrequency,
  writeInputFile,
  writeWordcloud,
} from "../../tests/site-input";
import { buildSite } from "./build-site";

const listFiles = async (directory: string): Promise<string[]> =>
  (await readdir(directory, { recursive: true, withFileTypes: true }))
    .filter((entry) => entry.isFile())
    .map((entry) =>
      path
        .relative(directory, path.join(entry.parentPath, entry.name))
        .replaceAll("\\", "/"),
    )
    .sort();

describe("buildSite", () => {
  const workDir = useWorkDir();
  const inputDir = () => path.join(workDir(), "input");
  const outputDir = () => path.join(workDir(), "dist");

  const build = () =>
    buildSite({ inputDir: inputDir(), outputDir: outputDir() });

  test("writes the index, a page per unit and a copy of each word cloud", async () => {
    await writeFrequency(inputDir(), dummyFrequency);
    await writeWordcloud(inputDir(), dummyUnit, DUMMY_PNG);

    await build();

    expect(await listFiles(outputDir())).toStrictEqual([
      "index.html",
      "units/group/hinatazaka46.html",
      "wordclouds/group/hinatazaka46.png",
    ]);
  });

  test("copies a word cloud byte for byte", async () => {
    await writeFrequency(inputDir(), dummyFrequency);
    await writeWordcloud(inputDir(), dummyUnit, DUMMY_PNG);

    await build();

    const copy = await readFile(
      path.join(outputDir(), "wordclouds", "group", "hinatazaka46.png"),
    );
    expect(new Uint8Array(copy)).toStrictEqual(DUMMY_PNG);
  });

  test("reports how many units it built", async () => {
    await writeFrequency(inputDir(), dummyFrequency);

    expect(await build()).toBe(1);
  });

  test("replaces what an earlier build left in the output", async () => {
    await writeFrequency(inputDir(), dummyFrequency);
    await writeInputFile(workDir(), "dist/stale.html", "stale");

    await build();

    expect(await listFiles(outputDir())).not.toContain("stale.html");
  });

  test("writes nothing when the input has no frequency JSON", async () => {
    await mkdir(inputDir(), { recursive: true });

    await expect(build()).rejects.toThrow(/no frequency JSON/);
    expect(await readdir(workDir())).toStrictEqual(["input"]);
  });

  test("keeps the earlier output and leaves nothing behind when the input is malformed", async () => {
    await writeInputFile(workDir(), "dist/index.html", "earlier");
    await writeInputFile(
      inputDir(),
      "frequencies/group/hinatazaka46.json",
      JSON.stringify({ ...dummyFrequency, lyrics: "ダミーの本文" }),
    );

    await expect(build()).rejects.toThrow(/hinatazaka46\.json/);
    expect(await readdir(workDir())).toStrictEqual(["dist", "input"]);
    expect(await readFile(path.join(outputDir(), "index.html"), "utf8")).toBe(
      "earlier",
    );
  });

  test("keeps the earlier output and leaves nothing behind when a word cloud cannot be copied", async () => {
    await writeInputFile(workDir(), "dist/index.html", "earlier");
    await writeFrequency(inputDir(), dummyFrequency);
    // A directory where the PNG should be: it exists, but cannot be copied.
    await mkdir(
      path.join(inputDir(), "wordclouds", "group", "hinatazaka46.png"),
      { recursive: true },
    );

    await expect(build()).rejects.toThrow(Error);
    expect(await readdir(workDir())).toStrictEqual(["dist", "input"]);
    expect(await readFile(path.join(outputDir(), "index.html"), "utf8")).toBe(
      "earlier",
    );
  });

  test("writes the pages as UTF-8", async () => {
    await writeFrequency(inputDir(), dummyFrequency);

    await build();

    const index = await readFile(path.join(outputDir(), "index.html"), "utf8");
    expect(index).toContain(dummyUnit.name);
  });
});
