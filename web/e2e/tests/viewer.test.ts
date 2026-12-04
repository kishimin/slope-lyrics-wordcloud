import {
  dummyStats,
  dummyUnit,
  dummyWords,
} from "../../src/tests/frequency-fixtures.ts";
import { expect, test } from "../fixtures.ts";

const GROUP_PAGE = `/units/${dummyUnit.kind}/${dummyUnit.id}.html`;
const SONG_PAGE = "/units/song/song-0123456789abcdef.html";
const HEADER_ROWS = 1;

test("the index links every unit to its page", async ({ viewerPage }) => {
  await viewerPage.navigate("/index.html");
  await viewerPage.unitLink(dummyUnit.name).click();

  await expect(viewerPage.mainHeading()).toHaveText(dummyUnit.name);
});

test("a unit with a word cloud shows an image that loads", async ({
  viewerPage,
}) => {
  await viewerPage.navigate(GROUP_PAGE);

  await expect(viewerPage.wordcloud()).toHaveJSProperty("naturalWidth", 4);
});

test("a unit page lists a row per word and its stats", async ({
  viewerPage,
}) => {
  await viewerPage.navigate(GROUP_PAGE);

  await expect(viewerPage.tableRows()).toHaveCount(
    dummyWords.length + HEADER_ROWS,
  );
  await expect(viewerPage.statValues()).toHaveText(
    Object.values(dummyStats).map(String),
  );
});

test("a unit without a word cloud shows no image and says so", async ({
  viewerPage,
}) => {
  await viewerPage.navigate(SONG_PAGE);

  await expect(viewerPage.noWordsMessage()).toBeVisible();
  await expect(viewerPage.wordcloud()).toHaveCount(0);
});

test.describe("without JavaScript", () => {
  test.use({ javaScriptEnabled: false });

  test("a unit page is readable", async ({ viewerPage }) => {
    await viewerPage.navigate(GROUP_PAGE);

    await expect(viewerPage.mainHeading()).toHaveText(dummyUnit.name);
    await expect(viewerPage.tableRows()).toHaveCount(
      dummyWords.length + HEADER_ROWS,
    );
  });
});
