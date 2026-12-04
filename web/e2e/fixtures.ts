import { expect, test as base } from "@playwright/test";
import { viewerPage } from "./pages/viewer-page.ts";

interface ViewerFixtures {
  viewerPage: ReturnType<typeof viewerPage>;
}

export const test = base.extend<ViewerFixtures>({
  // Not named `use`: oxlint reads a call of that name as a React hook.
  viewerPage: async ({ page }, provide) => {
    await provide(viewerPage(page));
  },
});

export { expect };
