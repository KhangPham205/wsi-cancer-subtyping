import { formatInteger, formatNumber, useLang, useT } from "../../i18n";
import type { Lang } from "../../i18n";
import { SlideMetadata } from "../../services/api";
import { formatBytes } from "../slide-browser/SlideBrowser";

interface MetadataPanelProps {
  metadata: SlideMetadata | null;
  loading: boolean;
  error: string | null;
}

export function MetadataPanel({ metadata, loading, error }: MetadataPanelProps) {
  const t = useT();
  const [lang] = useLang();
  return (
    <aside className="metadata-panel" data-testid="metadata-panel">
      <h2>{t("metadata.title")}</h2>
      {loading && <p className="muted">{t("metadata.loading")}</p>}
      {error && <p className="error" data-testid="metadata-error">{error}</p>}
      {!loading && !error && !metadata && <p className="muted">{t("metadata.select")}</p>}
      {metadata && (
        <>
          <dl className="metadata-grid">
            <Row label={t("metadata.slide")} value={metadata.display_name} />
            <Row label={t("metadata.width")} value={t("metadata.px", { value: formatInteger(metadata.width, lang) })} />
            <Row label={t("metadata.height")} value={t("metadata.px", { value: formatInteger(metadata.height, lang) })} />
            <Row label={t("metadata.native_levels")} value={formatInteger(metadata.level_count, lang)} />
            <Row label={t("metadata.mpp_x")} value={fmtNum(metadata.mpp_x, lang, 4)} />
            <Row label={t("metadata.mpp_y")} value={fmtNum(metadata.mpp_y, lang, 4)} />
            <Row label={t("metadata.objective_power")} value={fmtNum(metadata.objective_power, lang, 1)} />
            <Row label={t("metadata.vendor")} value={metadata.vendor ?? "—"} />
            <Row label={t("metadata.file_size")} value={formatBytes(metadata.file_size_bytes, lang)} />
          </dl>
          <details className="metadata-levels">
            <summary>{t("metadata.pyramid", { count: formatInteger(metadata.level_count, lang) })}</summary>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{t("metadata.col_level")}</th>
                    <th>{t("metadata.col_dimensions")}</th>
                    <th>{t("metadata.col_downsample")}</th>
                  </tr>
                </thead>
                <tbody>
                  {metadata.level_dimensions.map((dim, i) => (
                    <tr key={i}>
                      <td>{i}</td>
                      <td>
                        {dim[0]} × {dim[1]}
                      </td>
                      <td>{formatNumber(metadata.level_downsamples[i], lang, { fractionDigits: 2 })}×</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </aside>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </>
  );
}

function fmtNum(n: number | null, lang: Lang, digits = 4): string {
  return n === null ? "—" : formatNumber(n, lang, { fractionDigits: digits });
}
