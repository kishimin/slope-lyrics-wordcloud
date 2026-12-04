import { readFile, readdir, stat } from "node:fs/promises";
import path from "node:path";
import { ZodError } from "zod";
import { wordcloudFile } from "../../lib/site-paths";
import { parseFrequency } from "../../schemas/frequency.schema";
import type { Frequency } from "../../schemas/frequency.schema";

/** One unit of the build input: its frequency and where its word cloud is. */
export interface UnitSource {
  frequency: Frequency;
  /** The word cloud PNG in the input, or null when the unit has none. */
  wordcloudFile: string | null;
}

const FREQUENCIES_DIRECTORY = "frequencies";
const JSON_EXTENSION = ".json";

const isMissing = (error: unknown): boolean =>
  error instanceof Error && "code" in error && error.code === "ENOENT";

const listKindDirectories = async (inputDir: string): Promise<string[]> => {
  try {
    const entries = await readdir(path.join(inputDir, FREQUENCIES_DIRECTORY), {
      withFileTypes: true,
    });
    return entries
      .filter((entry) => entry.isDirectory())
      .map((entry) => entry.name)
      .sort();
  } catch (error) {
    if (isMissing(error)) return [];
    throw error;
  }
};

const listFrequencyFiles = async (
  inputDir: string,
  kind: string,
): Promise<string[]> => {
  const names = await readdir(path.join(inputDir, FREQUENCIES_DIRECTORY, kind));
  return names
    .filter((name) => name.endsWith(JSON_EXTENSION))
    .sort()
    .map((name) => `${FREQUENCIES_DIRECTORY}/${kind}/${name}`);
};

// The messages below name the file and the kind of problem, never the value
// or the key found there: a frequency JSON that is off the design's shape may
// be exactly the one that carries text that must not be shown or logged, and
// Zod's own messages quote the keys they do not recognize.
const describeProblem = (error: unknown): string => {
  if (error instanceof ZodError) {
    return error.issues
      .map((issue) => `${issue.path.join(".") || "(root)"}: ${issue.code}`)
      .join("; ");
  }
  return "not valid JSON";
};

const parseFrequencyFile = async (
  inputDir: string,
  relativePath: string,
): Promise<Frequency> => {
  const file = path.join(inputDir, ...relativePath.split("/"));
  try {
    return parseFrequency(JSON.parse(await readFile(file, "utf8")));
  } catch (error) {
    throw new Error(`${relativePath}: ${describeProblem(error)}`, {
      cause: error,
    });
  }
};

// The build writes a unit's pages under the unit's own kind and id, while the
// input is found by the file's place. Requiring the two to agree keeps one
// unit from being written from two files, or from a file other than the one
// the analysis wrote for it.
const placeOf = ({ unit }: Frequency): string =>
  `${FREQUENCIES_DIRECTORY}/${unit.kind}/${unit.id}${JSON_EXTENSION}`;

const readFrequency = async (
  inputDir: string,
  relativePath: string,
): Promise<Frequency> => {
  const frequency = await parseFrequencyFile(inputDir, relativePath);
  if (placeOf(frequency) !== relativePath) {
    throw new Error(
      `${relativePath}: the file's place does not match its unit`,
    );
  }
  return frequency;
};

const findWordcloud = async (
  inputDir: string,
  frequency: Frequency,
): Promise<string | null> => {
  const file = path.join(inputDir, ...wordcloudFile(frequency.unit).split("/"));
  try {
    await stat(file);
    return file;
  } catch (error) {
    if (isMissing(error)) return null;
    throw error;
  }
};

/**
 * Reads the units of a build input: `frequencies/<kind>/<id>.json` and, where
 * there is one, `wordclouds/<kind>/<id>.png`.
 * @param {string} inputDir - The build input directory.
 * @returns {Promise<UnitSource[]>} The units, in the order of their paths.
 * @throws {Error} When there is no frequency JSON, one does not match the design, or one sits where its unit does not belong.
 */
export const readSiteInput = async (
  inputDir: string,
): Promise<UnitSource[]> => {
  const kinds = await listKindDirectories(inputDir);
  const files = (
    await Promise.all(kinds.map((kind) => listFrequencyFiles(inputDir, kind)))
  ).flat();

  if (files.length === 0) {
    throw new Error(
      `no frequency JSON found under ${path.join(inputDir, FREQUENCIES_DIRECTORY)}`,
    );
  }

  return Promise.all(
    files.map(async (relativePath) => {
      const frequency = await readFrequency(inputDir, relativePath);
      return {
        frequency,
        wordcloudFile: await findWordcloud(inputDir, frequency),
      };
    }),
  );
};
