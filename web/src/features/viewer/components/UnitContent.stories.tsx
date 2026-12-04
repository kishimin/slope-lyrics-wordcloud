import type { Meta, StoryObj } from "@storybook/react-vite";
import { dummyFrequency } from "../../../tests/frequency-fixtures";
import { UnitContent } from "./UnitContent";

// A drawing of nothing, only so that the story has an image to show.
const WORDCLOUD_SRC =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='4' height='3'/%3E";

const meta = {
  title: "Viewer/UnitContent",
  component: UnitContent,
  args: { frequency: dummyFrequency, wordcloudSrc: WORDCLOUD_SRC },
} satisfies Meta<typeof UnitContent>;

export default meta;

type Story = StoryObj<typeof meta>;

export const WithWordcloud: Story = {};

export const WithoutWordcloud: Story = {
  args: {
    frequency: { ...dummyFrequency, words: [] },
    wordcloudSrc: null,
  },
};
