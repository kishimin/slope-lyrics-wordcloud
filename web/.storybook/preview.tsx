import type { Preview } from "@storybook/react-vite";

const preview: Preview = {
  // Generates a docs page for every story unless a story opts out with `tags: ['!autodocs']`.
  tags: ["autodocs"],
  parameters: {
    a11y: {
      // 'error' fails the story test on an accessibility violation.
      test: "error",
    },
  },
};

export default preview;
