import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, test } from "vitest";
import { dummyUnit } from "../../../tests/frequency-fixtures";
import { headings, links } from "../../../tests/html";
import { IndexPage } from "./IndexPage";

const songUnit = {
  ...dummyUnit,
  kind: "song" as const,
  id: "song-0123456789abcdef",
  name: "ダミー曲三",
};
const releaseUnit = {
  ...dummyUnit,
  kind: "release" as const,
  id: "release-fedcba9876543210",
  name: "ダミー作品三",
};

const render = (units = [dummyUnit, songUnit, releaseUnit]) =>
  renderToStaticMarkup(<IndexPage units={units} />);

describe("IndexPage", () => {
  test("names every unit and links it to the page of that unit", () => {
    expect(links(render())).toStrictEqual([
      { href: "units/song/song-0123456789abcdef.html", text: "ダミー曲三" },
      {
        href: "units/release/release-fedcba9876543210.html",
        text: "ダミー作品三",
      },
      { href: "units/group/hinatazaka46.html", text: "ダミー単位一" },
    ]);
  });

  test("arranges the units under a heading for each kind that has units", () => {
    expect(headings(render(), 2)).toStrictEqual(["曲", "作品", "グループ"]);
  });

  test("keeps the order of the input within a kind", () => {
    const later = {
      ...songUnit,
      id: "song-aaaaaaaaaaaaaaaa",
      name: "ダミー曲四",
    };

    expect(
      links(render([songUnit, later])).map(({ text }) => text),
    ).toStrictEqual(["ダミー曲三", "ダミー曲四"]);
  });
});
