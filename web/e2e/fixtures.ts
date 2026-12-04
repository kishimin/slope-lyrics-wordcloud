import { expect, test as base } from "@playwright/test";
import { viewerPage } from "./pages/viewer-page.ts";

interface ViewerFixtures {
  viewerPage: ReturnType<typeof viewerPage>;
}

export const test = base.extend<ViewerFixtures>({
  viewerPage: async ({ page }, use) => {
    await use(viewerPage(page));
  },
});

export { expect };
