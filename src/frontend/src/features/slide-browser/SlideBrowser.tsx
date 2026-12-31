import { useState } from "react";
import { Link } from "react-router-dom";
import { useLang, useT } from "../../i18n";
import type { Lang } from "../../i18n";
import { MODEL_PARAM, slidePath } from "../../routes";
import { ApiError, buildThumbnailUrl, SlideSummary } from "../../services/api";
import { deleteSlide } from "../../services/uploadApi";
import { formatBytes } from "./formatBytes";

interface SlideBrowserProps {
  slides: SlideSummary[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

const PATH_TOKEN = "{path}";

/** Lower case without accents, so "phoi" finds "Phổi". */
function searchKey(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/gi, "d").toLowerCase().trim();
}

export function SlideBrowser({ slides, loading, error, onRefresh }: SlideBrowserProps) {
  const t = useT();
  const [lang] = useLang();
  const [query, setQuery] = useState("");
  const shown = slides.filter((s) => searchKey(s.display_name).includes(searchKey(query)));
  // The empty-state sentence carries the data folder as a {path} token that is rendered as <code> (never as HTML).
  const [emptyBefore, emptyAfter = ""] = t("slides.empty").split(PATH_TOKEN);
  return (
    <section className="slide-browser" data-testid="slide-browser" aria-label={t("slides.title")}>
      <div className="slide-browser__tools">
        {slides.length > 0 && (
          <>
            <input
              type="search"
              className="slide-browser__search"
              data-testid="slides-search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("slides.search")}
              aria-label={t("slides.search")}
            />
            <span className="muted" role="status" data-testid="slides-count">
              {t("slides.count", { shown: shown.length, total: slides.length })}
            </span>
          </>
        )}
        <button className="processing-btn" onClick={onRefresh} disabled={loading}>
          {t("slides.refresh")}
        </button>
      </div>

      {loading && slides.length === 0 && <p className="muted" data-testid="slides-loading">{t("slides.loading")}</p>}
      {error !== null && (
        <div className="slide-browser__error" role="alert" data-testid="slides-error">
          <p className="error">
            {t("slides.load_failed")} {error}
          </p>
          <button className="processing-btn" onClick={onRefresh} disabled={loading}>
            {t("slides.retry")}
          </button>
        </div>
      )}
      {!loading && error === null && slides.length === 0 && (
        <p className="muted" data-testid="slides-empty">
          {emptyBefore}<code>data/raw/</code>{emptyAfter}
        </p>
      )}
      {slides.length > 0 && shown.length === 0 && (
        <div data-testid="slides-no-match">
          <p>{t("slides.no_match", { query: query.trim() })}</p>
          <button className="processing-btn" onClick={() => setQuery("")}>
            {t("slides.clear_search")}
          </button>
        </div>
      )}
      {shown.length > 0 && (
        <ul className="slide-browser__list" data-testid="slides-list">
          {shown.map((s) => (
            <SlideCard key={s.slide_id} slide={s} lang={lang} onDeleted={onRefresh} />
          ))}
        </ul>
      )}
    </section>
  );
}

function SlideCard({ slide, lang, onDeleted }: { slide: SlideSummary; lang: Lang; onDeleted: () => void }) {
  const t = useT();
  const readable = slide.status === "ready";
  const state = readable ? slide.analysis_state : null;
  const body = (
    <>
      <Thumbnail slide={slide} />
      <span className="slide-item__name">{slide.display_name}</span>
      <span className="slide-item__meta">{formatBytes(slide.file_size_bytes, lang)}</span>
    </>
  );
  return (
    <li className="slide-card">
      {readable ? (
        <Link className="slide-item" to={slidePath(slide.slide_id)}>
          {body}
        </Link>
      ) : (
        <div className="slide-item slide-item--unavailable">{body}</div>
      )}
      {slide.cohort_partition === "development" && (
        <div className="slide-card__tag">
          <span className="slide-item__cohort" data-testid={`slides-dev-cohort-${slide.slide_id}`}>
            {t("slides.dev_cohort")}
          </span>
        </div>
      )}
      <div className="slide-card__foot">
        {slide.status !== "ready" && <span className="error">{t(`slides.file.${slide.status}`)}</span>}
        {state && (
          <span className={`slide-state slide-state--${state}`} data-testid={`slide-state-${slide.slide_id}`}>
            {t(`slides.state.${state}`)}
          </span>
        )}
        {readable && slide.result_model_id && (
          <Link
            className="slide-card__result"
            to={{
              pathname: slidePath(slide.slide_id, "screening"),
              search: `?${MODEL_PARAM}=${encodeURIComponent(slide.result_model_id)}`,
            }}
            aria-label={t("slides.view_result_aria", { name: slide.display_name })}
          >
            {t("slides.view_result")}
          </Link>
        )}
      </div>
      {slide.can_delete && <DeleteSlide slide={slide} onDeleted={onDeleted} />}
    </li>
  );
}

/** Two steps, inline: the second names what is lost. Only slides uploaded from the browser have it. */
function DeleteSlide({ slide, onDeleted }: { slide: SlideSummary; onDeleted: () => void }) {
  const t = useT();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const remove = () => {
    setBusy(true);
    setError(null);
    deleteSlide(slide.slide_id)
      .then(onDeleted)
      .catch((e: unknown) => {
        const code = e instanceof ApiError ? e.code : "";
        if (code === "slide_not_found") return onDeleted(); // someone else already deleted it
        setError(t(code === "slide_busy" ? "slides.delete_busy" : "slides.delete_failed"));
        setBusy(false);
      });
  };

  return (
    <div className="slide-card__delete">
      {asking ? (
        <>
          <p>{t("slides.delete_confirm")}</p>
          {error !== null && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="processing-btn slide-card__danger" onClick={remove} disabled={busy}>
            {t(busy ? "slides.deleting" : "slides.delete")}
          </button>
          <button
            type="button"
            className="processing-btn"
            autoFocus
            onClick={() => {
              setAsking(false);
              setError(null);
            }}
            disabled={busy}
          >
            {t("slides.delete_cancel")}
          </button>
        </>
      ) : (
        <button
          type="button"
          className="slide-card__delete-link"
          aria-label={t("slides.delete_aria", { name: slide.display_name })}
          onClick={() => setAsking(true)}
        >
          {t("slides.delete")}
        </button>
      )}
    </div>
  );
}

/** Decorative: the slide name beside it is the link text. A slide without a picture still opens. */
function Thumbnail({ slide }: { slide: SlideSummary }) {
  const t = useT();
  const [failed, setFailed] = useState(slide.status !== "ready");
  return (
    <span className="slide-item__thumb">
      {failed ? (
        <span className="muted">{t("slides.no_preview")}</span>
      ) : (
        <img src={buildThumbnailUrl(slide.slide_id)} alt="" loading="lazy" onError={() => setFailed(true)} />
      )}
    </span>
  );
}
