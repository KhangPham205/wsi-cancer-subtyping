import { useLang } from "../../i18n";
import { useSafetyTexts } from "../../i18n/safetyTexts";
import { bt } from "./texts";

/**
 * Quiet caption block of source statements (Phase 15, D-34): the NCI
 * credit, the CDC statement and the OGL statement from the backend
 * `report_ui` set. Licence labels elsewhere come from the contract only;
 * nothing is composed here.
 */
export function AboutLicences() {
  const [lang] = useLang();
  const { texts } = useSafetyTexts(lang);
  const table = texts?.texts ?? null;
  const lines = [
    bt(table, "about.nci_credit"),
    bt(table, "about.cdc_statement"),
    bt(table, "about.ogl_statement"),
  ].filter((line): line is string => line !== null);
  if (lines.length === 0) {
    return null;
  }
  return (
    <div className="about-licences muted" data-testid="about-licences">
      {lines.map((line) => (
        <p key={line.slice(0, 24)}>{line}</p>
      ))}
    </div>
  );
}
