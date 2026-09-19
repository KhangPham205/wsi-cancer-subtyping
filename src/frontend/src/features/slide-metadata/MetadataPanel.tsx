import { SlideMetadata } from "../../services/api";
import { formatBytes } from "../slide-browser/SlideBrowser";

interface MetadataPanelProps {
  metadata: SlideMetadata | null;
  loading: boolean;
  error: string | null;
}

export function MetadataPanel({ metadata, loading, error }: MetadataPanelProps) {
  return (
    <aside className="metadata-panel" data-testid="metadata-panel">
      <h2>Metadata</h2>
      {loading && <p className="muted">Loading metadata…</p>}
      {error && <p className="error" data-testid="metadata-error">{error}</p>}
      {!loading && !error && !metadata && <p className="muted">Select a slide to inspect.</p>}
      {metadata && (
        <>
          <dl className="metadata-grid">
            <Row label="Slide" value={metadata.display_name} />
            <Row label="Width" value={`${metadata.width.toLocaleString()} px`} />
            <Row label="Height" value={`${metadata.height.toLocaleString()} px`} />
            <Row label="Native levels" value={String(metadata.level_count)} />
            <Row label="MPP X" value={fmtNum(metadata.mpp_x, 4)} />
            <Row label="MPP Y" value={fmtNum(metadata.mpp_y, 4)} />
            <Row label="Objective power" value={fmtNum(metadata.objective_power, 1)} />
            <Row label="Vendor" value={metadata.vendor ?? "—"} />
            <Row label="File size" value={formatBytes(metadata.file_size_bytes)} />
          </dl>
          <details className="metadata-levels">
            <summary>Pyramid levels ({metadata.level_count})</summary>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>L</th>
                    <th>Dimensions</th>
                    <th>Downsample</th>
                  </tr>
                </thead>
                <tbody>
                  {metadata.level_dimensions.map((dim, i) => (
                    <tr key={i}>
                      <td>{i}</td>
                      <td>
                        {dim[0]} × {dim[1]}
                      </td>
                      <td>{metadata.level_downsamples[i].toFixed(2)}×</td>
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

function fmtNum(n: number | null, digits = 4): string {
  return n === null ? "—" : n.toFixed(digits);
}
