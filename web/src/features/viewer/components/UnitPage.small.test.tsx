import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";
import { dummyFrequency, dummyUnit } from "../../../tests/frequency-fixtures";
import {
  dataRows,
  headings,
  imageSources,
  links,
  textNodes,
} from "../../../tests/html";
import { UnitPage } from "./UnitPage";

const WORDCLOUD_SRC = "../../wordclouds/group/hinatazaka46.png";
const NO_WORDS = "表示する語がありません";

const pageHtml = (wordcloudSrc: string | null, words = dummyFrequency.words) =>
  renderToStaticMarkup(
    <UnitPage
      frequency={{ ...dummyFrequency, words }}
      wordcloudSrc={wordcloudSrc}
    />,
  );

describe("UnitPage", () => {
  test("shows the display name of the unit as the main heading", () => {
    expect(headings(pageHtml(WORDCLOUD_SRC), 1)).toStrictEqual([
      dummyUnit.name,
    ]);
  });

  test("links nowhere, because a unit's page has no navigation of its own", () => {
    expect(links(pageHtml(WORDCLOUD_SRC))).toStrictEqual([]);
  });

  test("shows the word cloud image from the given path when the unit has one", () => {
    const view = pageHtml(WORDCLOUD_SRC);

    expect(imageSources(view)).toStrictEqual([WORDCLOUD_SRC]);
    expect(textNodes(view)).not.toContain(NO_WORDS);
  });

  test("shows no image and says there are no words to show when the unit has no word cloud", () => {
    const view = pageHtml(null, []);

    expect(imageSources(view)).toStrictEqual([]);
    expect(textNodes(view)).toContain(NO_WORDS);
  });

  // The image and the message follow the PNG alone: a unit can have words in
  // its frequency JSON and still have no PNG, or the other way round.
  test("shows no image and says there are no words to show when the unit has words but no word cloud", () => {
    const view = pageHtml(null);

    expect(imageSources(view)).toStrictEqual([]);
    expect(textNodes(view)).toContain(NO_WORDS);
    expect(dataRows(view)).toHaveLength(dummyFrequency.words.length);
  });

  test("shows the image and not the message when the unit has a word cloud but no words", () => {
    const view = pageHtml(WORDCLOUD_SRC, []);

    expect(imageSources(view)).toStrictEqual([WORDCLOUD_SRC]);
    expect(textNodes(view)).not.toContain(NO_WORDS);
    expect(dataRows(view)).toStrictEqual([]);
  });

  test("lists one table row per word in order with its rank, the word and its count", () => {
    expect(dataRows(pageHtml(WORDCLOUD_SRC))).toStrictEqual([
      ["1", "ダミー語一", "5"],
      ["2", "ダミー語二", "3"],
      ["3", "ダミー語三", "3"],
    ]);
  });

  test("lists no table row for a unit without words", () => {
    expect(dataRows(pageHtml(null, []))).toStrictEqual([]);
  });

  test.each([
    ["曲数", "7"],
    ["延べ語数", "4321"],
    ["異なり語数", "123"],
    ["未取得曲数", "2"],
  ])("shows the stat %s with its value %s next to it", (name, value) => {
    const nodes = textNodes(pageHtml(WORDCLOUD_SRC));

    expect(nodes[nodes.indexOf(name) + 1]).toBe(value);
  });

  test("shows a word that looks like markup as text", () => {
    const words = [{ word: "<b>ダミー</b>", count: 1 }];
    const view = pageHtml(WORDCLOUD_SRC, words);

    expect(view).not.toContain("<b>");
    expect(dataRows(view)).toStrictEqual([["1", "<b>ダミー</b>", "1"]]);
  });
});
