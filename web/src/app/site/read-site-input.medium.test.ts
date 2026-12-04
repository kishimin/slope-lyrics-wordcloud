import path from "node:path";
import { describe, expect, test } from "vitest";
import {
  dummyFrequency,
  dummyStats,
  dummyUnit,
} from "../../tests/frequency-fixtures";
import {
  DUMMY_PNG,
  useWorkDir,
  writeFrequency,
  writeInputFile,
  writeWordcloud,
} from "../../tests/site-input";
import { readSiteInput } from "./read-site-input";

const withLyrics = "ダミーの本文";
const song = {
  unit: {
    ...dummyUnit,
    kind: "song" as const,
    id: "song-0123456789abcdef",
    name: "ダミー曲三",
  },
  words: [],
  stats: { ...dummyStats, songs: 0 },
};

describe("readSiteInput", () => {
  const inputDir = useWorkDir();

  test("reads every frequency JSON in the order of its path with the word cloud it has", async () => {
    await writeFrequency(inputDir(), dummyFrequency);
    await writeFrequency(inputDir(), song);
    await writeWordcloud(inputDir(), dummyUnit, DUMMY_PNG);

    const units = await readSiteInput(inputDir());

    expect(units).toStrictEqual([
      {
        frequency: dummyFrequency,
        wordcloudFile: path.join(
          inputDir(),
          "wordclouds",
          "group",
          "hinatazaka46.png",
        ),
      },
      { frequency: song, wordcloudFile: null },
    ]);
  });

  test("ignores files in the input that are not frequency JSON", async () => {
    await writeFrequency(inputDir(), dummyFrequency);
    await writeInputFile(inputDir(), "frequencies/group/notes.txt", "ダミー");

    expect(await readSiteInput(inputDir())).toHaveLength(1);
  });

  test("fails when the input has no frequency JSON", async () => {
    await writeWordcloud(inputDir(), dummyUnit, DUMMY_PNG);

    await expect(readSiteInput(inputDir())).rejects.toThrow(
      /no frequency JSON/,
    );
  });

  test("fails when the input directory does not exist", async () => {
    await expect(
      readSiteInput(path.join(inputDir(), "missing")),
    ).rejects.toThrow(/no frequency JSON/);
  });

  test("fails naming the file when a frequency JSON has a key the design does not define", async () => {
    await writeFrequency(inputDir(), dummyFrequency);
    await writeInputFile(
      inputDir(),
      "frequencies/song/song-0123456789abcdef.json",
      JSON.stringify({ ...song, lyrics: withLyrics }),
    );

    await expect(readSiteInput(inputDir())).rejects.toThrow(
      /frequencies\/song\/song-0123456789abcdef\.json/,
    );
  });

  test("does not repeat what a malformed frequency JSON holds in its error", async () => {
    await writeInputFile(
      inputDir(),
      "frequencies/group/hinatazaka46.json",
      JSON.stringify({ ...dummyFrequency, words: withLyrics }),
    );

    const error = await readSiteInput(inputDir()).catch(
      (failure: unknown) => failure,
    );

    expect(String(error)).not.toContain(withLyrics);
  });

  test("fails naming the file when a frequency JSON is not JSON", async () => {
    await writeInputFile(
      inputDir(),
      "frequencies/group/hinatazaka46.json",
      "not json",
    );

    await expect(readSiteInput(inputDir())).rejects.toThrow(
      /frequencies\/group\/hinatazaka46\.json/,
    );
  });
});
