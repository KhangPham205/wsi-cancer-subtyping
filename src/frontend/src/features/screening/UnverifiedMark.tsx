import { useT } from "../../i18n";

/** Inline UNVERIFIED flag that follows unreviewed VI safety texts and VI class names (D-44). */
export function UnverifiedMark() {
  const t = useT();
  return (
    <span className="unverified-mark" data-testid="unverified-marker" title={t("i18n.unverified_title")}>
      {t("i18n.unverified")}
    </span>
  );
}
