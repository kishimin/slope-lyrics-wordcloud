import { describe, expect, test } from "vitest";
import {
  dummyFrequency,
  dummyStats,
  dummyUnit,
} from "../../tests/frequency-fixtures";
import { imageSources, links } from "../../tests/html";
import { renderSite } from "./render-site";

const emptySong = {
  unit: {
    ...dummyUnit,
    kind: "song" as const,
    id: "song-0123456789abcdef",
    name: "ダミー曲三",
  },
  words: [],
  stats: { ...dummyStats, songs: 0, tokens: 0, types: 0 },
};

const units = [
  { frequency: dummyFrequency, wordcloudFile: "group.png" },
  { frequency: emptySong, wordcloudFile: null },
];

const htmlOf = (file: string) => {
  const found = renderSite(units).find((page) => page.file === file);
  if (found === undefined) throw new Error(`${file} was not rendered`);
  return found.html;
};

describe("renderSite", () => {
  test("renders the index and one page per unit at the paths the design names", () => {
    expect(renderSite(units).map(({ file }) => file)).toStrictEqual([
      "index.html",
      "units/group/hinatazaka46.html",
      "units/song/song-0123456789abcdef.html",
    ]);
  });

  test("renders every page as a complete HTML document", () => {
    const starts = renderSite(units).map(({ html }) =>
      html.startsWith("<!DOCTYPE html><html"),
    );

    expect(starts).toStrictEqual([true, true, true]);
  });

  test("links the index to the page of every unit", () => {
    expect(links(htmlOf("index.html")).map(({ href }) => href)).toStrictEqual([
      "units/song/song-0123456789abcdef.html",
      "units/group/hinatazaka46.html",
    ]);
  });

  test("shows the word cloud of a unit that has one through the path of its copy", () => {
    expect(imageSources(htmlOf("units/group/hinatazaka46.html"))).toStrictEqual(
      ["../../wordclouds/group/hinatazaka46.png"],
    );
  });

  test("shows no image on the page of a unit without a word cloud", () => {
    expect(
      imageSources(htmlOf("units/song/song-0123456789abcdef.html")),
    ).toStrictEqual([]);
  });
});
