import { unitPageFile } from "../../../lib/site-paths";
import { UNIT_KINDS } from "../../../schemas/frequency.schema";
import type { FrequencyUnit } from "../../../schemas/frequency.schema";
import { KIND_LABELS, SITE_TITLE } from "../site-text";
import { PageDocument } from "./PageDocument";

interface IndexPageProps {
  units: readonly FrequencyUnit[];
}

/** The index: every unit, arranged by kind, each linking to its page. */
export const IndexPage = ({ units }: IndexPageProps) => (
  <PageDocument title={SITE_TITLE}>
    <main>
      <h1>{SITE_TITLE}</h1>
      {UNIT_KINDS.map((kind) => {
        const unitsOfKind = units.filter((unit) => unit.kind === kind);
        if (unitsOfKind.length === 0) return null;

        return (
          <section key={kind}>
            <h2>{KIND_LABELS[kind]}</h2>
            <ul>
              {unitsOfKind.map((unit) => (
                <li key={unit.id}>
                  <a href={unitPageFile(unit)}>{unit.name}</a>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </main>
  </PageDocument>
);
