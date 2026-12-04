import { indexFileFromUnitPage } from "../../../lib/site-paths";
import type { Frequency } from "../../../schemas/frequency.schema";
import {
  BACK_TO_INDEX_TEXT,
  NO_WORDS_TEXT,
  SECTION_HEADINGS,
  STAT_LABELS,
  TABLE_HEADINGS,
} from "../site-text";
import { PageDocument } from "./PageDocument";

interface UnitPageProps {
  frequency: Frequency;
  /** The image's address from the page, or null when the unit has no word cloud. */
  wordcloudSrc: string | null;
}

/** The page of one unit: its word cloud, its top words and its stats. */
export const UnitPage = ({ frequency, wordcloudSrc }: UnitPageProps) => {
  const { unit, words, stats } = frequency;

  return (
    <PageDocument title={unit.name}>
      <p>
        <a href={indexFileFromUnitPage()}>{BACK_TO_INDEX_TEXT}</a>
      </p>
      <h1>{unit.name}</h1>
      <section>
        <h2>{SECTION_HEADINGS.wordcloud}</h2>
        {wordcloudSrc === null ? (
          <p>{NO_WORDS_TEXT}</p>
        ) : (
          <img src={wordcloudSrc} alt={`${unit.name}のワードクラウド`} />
        )}
      </section>
      {words.length > 0 ? (
        <section>
          <h2>{SECTION_HEADINGS.words}</h2>
          <table>
            <thead>
              <tr>
                <th scope={"col"}>{TABLE_HEADINGS.rank}</th>
                <th scope={"col"}>{TABLE_HEADINGS.word}</th>
                <th scope={"col"}>{TABLE_HEADINGS.count}</th>
              </tr>
            </thead>
            <tbody>
              {words.map(({ word, count }, index) => (
                <tr key={index}>
                  <td>{index + 1}</td>
                  <td>{word}</td>
                  <td>{count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
      <section>
        <h2>{SECTION_HEADINGS.stats}</h2>
        <dl>
          {STAT_LABELS.map(({ key, label }) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{stats[key]}</dd>
            </div>
          ))}
        </dl>
      </section>
    </PageDocument>
  );
};
