import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach } from "vitest";
import type { Frequency, FrequencyUnit } from "../schemas/frequency.schema";

// Not a decodable image: the build copies a word cloud without reading it, so
// any bytes show whether the copy is byte for byte.
export const DUMMY_PNG = Uint8Array.of(0x89, 0x50, 0x4e, 0x47, 0, 1, 2, 255);

type UnitAddress = Pick<FrequencyUnit, "kind" | "id">;

/**
 * Gives each test of the surrounding suite its own empty directory.
 * @returns {() => string} A function that returns the directory of the running test.
 */
export const useWorkDir = (): (() => string) => {
  const state = { dir: "" };

  beforeEach(async () => {
    state.dir = await mkdtemp(path.join(tmpdir(), "slw-site-"));
  });
  afterEach(async () => {
    await rm(state.dir, { recursive: true, force: true });
  });

  return () => state.dir;
};

/**
 * Writes a file of a build input, creating the directories above it.
 * @param {string} inputDir - The build input directory.
 * @param {string} relativePath - The path of the file below it, with `/`.
 * @param {string | Uint8Array} contents - What to write.
 * @returns {Promise<void>} Resolves when the file is written.
 */
export const writeInputFile = async (
  inputDir: string,
  relativePath: string,
  contents: string | Uint8Array,
): Promise<void> => {
  const file = path.join(inputDir, ...relativePath.split("/"));
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, contents);
};

/**
 * Writes a frequency JSON where the analysis would put it.
 * @param {string} inputDir - The build input directory.
 * @param {Frequency} frequency - The frequency to write.
 * @returns {Promise<void>} Resolves when the file is written.
 */
export const writeFrequency = (
  inputDir: string,
  frequency: Frequency,
): Promise<void> =>
  writeInputFile(
    inputDir,
    `frequencies/${frequency.unit.kind}/${frequency.unit.id}.json`,
    JSON.stringify(frequency),
  );

/**
 * Writes a word cloud where the analysis would put it.
 * @param {string} inputDir - The build input directory.
 * @param {UnitAddress} unit - The unit the word cloud belongs to.
 * @param {Uint8Array} bytes - The content of the file.
 * @returns {Promise<void>} Resolves when the file is written.
 */
export const writeWordcloud = (
  inputDir: string,
  unit: UnitAddress,
  bytes: Uint8Array,
): Promise<void> =>
  writeInputFile(inputDir, `wordclouds/${unit.kind}/${unit.id}.png`, bytes);
