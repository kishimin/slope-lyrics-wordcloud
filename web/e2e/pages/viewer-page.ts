import {
  NO_WORDS_TEXT,
  WORDCLOUD_NAME,
  exactName,
} from "../selectors/viewer-selectors.ts";
import type { Page } from "@playwright/test";

/**
 * The index and the unit pages of the built site, as a reader sees them.
 * @param {Page} page - The Playwright page of the running test.
 * @returns The things a test can do and look at on the site.
 */
export const viewerPage = (page: Page) => {
  const navigate = async (path: string) => {
    await page.goto(path);
  };
  const unitLink = (name: string) =>
    page.getByRole("link", { name: exactName(name) });
  const mainHeading = () => page.getByRole("heading", { level: 1 });
  const wordcloud = () => page.getByRole("img", { name: WORDCLOUD_NAME });
  const noWordsMessage = () => page.getByText(NO_WORDS_TEXT);
  const tableRows = () => page.getByRole("table").getByRole("row");
  const statValues = () => page.getByRole("definition");

  return {
    navigate,
    unitLink,
    mainHeading,
    wordcloud,
    noWordsMessage,
    tableRows,
    statValues,
  };
};
