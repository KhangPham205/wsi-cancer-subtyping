import type { Lang } from "./format";
import { useLang, useT } from "./I18nProvider";

const OPTIONS: readonly { lang: Lang; label: string }[] = [
  { lang: "en", label: "EN" },
  { lang: "vi", label: "VI" },
];

/** Header EN/VI switch (D-41). Native buttons, so Tab/Space/Enter work and focus stays on the pressed button. */
export function LanguageToggle() {
  const t = useT();
  const [lang, setLang] = useLang();
  return (
    <div role="group" aria-label={t("lang.label")} className="lang-toggle" data-testid="lang-toggle">
      {OPTIONS.map((option) => (
        <button
          key={option.lang}
          type="button"
          className="lang-toggle__btn"
          data-testid={`lang-toggle-${option.lang}`}
          aria-pressed={lang === option.lang}
          lang={option.lang === "vi" ? "vi" : undefined}
          onClick={() => {
            if (option.lang !== lang) {
              setLang(option.lang);
            }
          }}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
