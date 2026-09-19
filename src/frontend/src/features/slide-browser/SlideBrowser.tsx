import { SlideSummary } from "../../services/api";

interface SlideBrowserProps {
  slides: SlideSummary[];
  loading: boolean;
  error: string | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onRefresh: () => void;
}

export function SlideBrowser({
  slides,
  loading,
  error,
  selectedId,
  onSelect,
  onRefresh,
}: SlideBrowserProps) {
  return (
    <aside className="slide-browser" data-testid="slide-browser">
      <header className="slide-browser__head">
        <h2>Slides</h2>
        <button
          className="icon-btn"
          onClick={onRefresh}
          disabled={loading}
          title="Refresh slide list"
          aria-label="Refresh"
        >
          ⟳
        </button>
      </header>

      {loading && <p className="muted" data-testid="slides-loading">Loading slides…</p>}
      {error && <p className="error" data-testid="slides-error">{error}</p>}
      {!loading && !error && slides.length === 0 && (
        <p className="muted" data-testid="slides-empty">
          No slides found. Place .svs files in <code>data/raw/</code> and restart the backend.
        </p>
      )}
      {!loading && !error && slides.length > 0 && (
        <ul className="slide-browser__list" data-testid="slides-list">
          {slides.map((s) => (
            <li key={s.slide_id}>
              <button
                className={
                  "slide-item" + (s.slide_id === selectedId ? " slide-item--selected" : "")
                }
                onClick={() => onSelect(s.slide_id)}
                disabled={s.status !== "ready"}
                aria-current={s.slide_id === selectedId ? "true" : undefined}
              >
                <span className="slide-item__name">{s.display_name}</span>
                <span className="slide-item__meta">
                  {formatBytes(s.file_size_bytes)} · {s.status}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}
