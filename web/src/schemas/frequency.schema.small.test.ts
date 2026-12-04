import { describe, expect, test } from "vitest";
import { ZodError } from "zod";
import {
  dummyFrequency,
  dummySong,
  dummyStats,
  dummyUnit,
  dummyWords,
} from "../tests/frequency-fixtures";
import { parseFrequency } from "./frequency.schema";

const withLyrics = "ダミーの本文";

describe("parseFrequency", () => {
  test("returns the unit, the words in order and the stats of a frequency JSON in the design's shape", () => {
    const frequency = parseFrequency(dummyFrequency);

    expect(frequency).toStrictEqual(dummyFrequency);
  });

  test("accepts a unit without words", () => {
    const frequency = parseFrequency({ ...dummyFrequency, words: [] });

    expect(frequency.words).toStrictEqual([]);
  });

  test.each([
    ["the top level", { ...dummyFrequency, lyrics: withLyrics }],
    [
      "the unit",
      { ...dummyFrequency, unit: { ...dummyUnit, lyrics: withLyrics } },
    ],
    [
      "a song",
      {
        ...dummyFrequency,
        unit: {
          ...dummyUnit,
          songs: [{ ...dummySong, lyrics: withLyrics }],
        },
      },
    ],
    [
      "a word",
      {
        ...dummyFrequency,
        words: [{ ...dummyWords[0], context: withLyrics }],
      },
    ],
    ["the stats", { ...dummyFrequency, stats: { ...dummyStats, lines: 1 } }],
  ])("rejects a key the design does not define on %s", (_place, input) => {
    expect(() => parseFrequency(input)).toThrow(ZodError);
  });

  test.each([
    ["words are missing", { unit: dummyUnit, stats: dummyStats }],
    [
      "a stat is missing",
      { ...dummyFrequency, stats: { songs: 7, tokens: 4321, types: 123 } },
    ],
    [
      "a count is not a number",
      { ...dummyFrequency, words: [{ word: "ダミー語一", count: "5" }] },
    ],
    [
      "a word is not a string",
      { ...dummyFrequency, words: [{ word: 5, count: 5 }] },
    ],
    [
      "the songs are not a list",
      { ...dummyFrequency, unit: { ...dummyUnit, songs: "ダミー曲一" } },
    ],
    ["the input is not an object", "ダミー"],
  ])("rejects a frequency JSON whose %s", (_reason, input) => {
    expect(() => parseFrequency(input)).toThrow(ZodError);
  });

  test.each([
    ["a kind the design does not define", { ...dummyUnit, kind: "artist" }],
    ["an id with a path separator", { ...dummyUnit, id: "../outside" }],
    ["an id with an upper case letter", { ...dummyUnit, id: "Group" }],
    ["an empty id", { ...dummyUnit, id: "" }],
  ])("rejects a unit with %s", (_reason, unit) => {
    expect(() => parseFrequency({ ...dummyFrequency, unit })).toThrow(
      ZodError,
    );
  });
});
