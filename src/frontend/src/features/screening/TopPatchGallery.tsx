import { useState } from "react";
import { Tabs } from "../../components/Tabs";
import { formatInteger, formatPercent, safetyText, useLang, useT } from "../../i18n";
import type { Lang, TranslateFn } from "../../i18n";
import { patchImageUrl } from "../../services/api";
import type { AttentionSummary, PatchRankEntry, SafetyTextsPayload } from "../../services/api";
import type { Level0Rect } from "../wsi-viewer/heatmapLayer";
import { UnverifiedMark } from "./UnverifiedMark";

/**
 * The patch gallery of the Screening tab: the most attended patches, the least attended ones and, when the model has a per-class
 * contribution, the patches that support each class most (D-40, XAI-04).
 *
 * - Every surface is captioned with the backend `gallery_note` safety text ("association, not localisation"); patches are never
 *   called annotated or detected tumour (R-19, T-10-25-01).
 * - Thumbnails come only from `patchImageUrl` (inference-id and index guards, T-10-25-02), are `loading="lazy"` and 128 px
 *   (T-10-25-03). A failed or unbuildable image is replaced by a dashed box; rank, coordinates and "Show in viewer" stay usable.
 * - "Show in viewer" only reports the patch rectangle; the parent decides what the viewer does with it. The tile last sent is marked
 *   `aria-current`, either by the parent through `focusedRank` (rank in the most-attended list) or, when `focusedRank` is omitted,
 *   by this component; the local mark is dropped when the inference changes.
 * - The least-attended `<details>` is always rendered. When the two lists can share patches (N <= k + bottom) it opens with a
 *   `gallery.least_overlap_note` line (D-40).
 */

export interface TopPatchGalleryProps {
  summary: AttentionSummary;
  inferenceId: string;
  onShowInViewer: (rect: Level0Rect) => void;
  /** Rank (in the most-attended list) of the tile the parent shows as current; omit to let the gallery track the last click. */
  focusedRank?: number | null;
  texts: SafetyTextsPayload | null;
}

const THUMB_SIZE = 128;
const MAX_TOP = 8;
const MAX_BOTTOM = 4;

/** Where a tile lives, so the same rank in two lists never shares a test id or a "current" mark. */
type Section = { kind: "top" } | { kind: "least" } | { kind: "contribution"; cls: string };

function tileKey(section: Section, rank: number): string {
  return section.kind === "contribution" ? `contribution:${section.cls}:${rank}` : `${section.kind}:${rank}`;
}

function tileTestId(section: Section, rank: number): string {
  switch (section.kind) {
    case "top":
      return `gallery-tile-${rank}`;
    case "least":
      return `gallery-least-tile-${rank}`;
    default:
      return `gallery-contribution-${section.cls}-tile-${rank}`;
  }
}

function showTestId(section: Section, rank: number): string {
  switch (section.kind) {
    case "top":
      return `gallery-show-${rank}`;
    case "least":
      return `gallery-least-show-${rank}`;
    default:
      return `gallery-contribution-${section.cls}-show-${rank}`;
  }
}

function rankPctText(value: number, lang: Lang): string {
  try {
    return formatPercent(Math.min(Math.max(value / 100, 0), 1), lang, 2);
  } catch {
    return "–";
  }
}

function countText(value: number, lang: Lang): string {
  try {
    return formatInteger(value, lang);
  } catch {
    return "–";
  }
}

/** The thumbnail URL, or null when the inference id or the patch index is not acceptable (the tile then shows its unavailable box). */
function thumbUrl(inferenceId: string, patchIndex: number): string | null {
  try {
    return patchImageUrl(inferenceId, patchIndex, THUMB_SIZE);
  } catch {
    return null;
  }
}

interface TileProps {
  entry: PatchRankEntry;
  section: Section;
  inferenceId: string;
  patchCount: number;
  current: boolean;
  onShow: () => void;
  t: TranslateFn;
  lang: Lang;
}

function Tile({ entry, section, inferenceId, patchCount, current, onShow, t, lang }: TileProps) {
  const url = thumbUrl(inferenceId, entry.patch_index);
  const [failed, setFailed] = useState(false);
  return (
    <li
      className={current ? "gallery-tile gallery-tile--current" : "gallery-tile"}
      data-testid={tileTestId(section, entry.rank)}
      aria-current={current ? "true" : undefined}
    >
      {url !== null && !failed ? (
        <img
          className="gallery-tile__image"
          src={url}
          alt={t("gallery.tile_alt", { rank: entry.rank, n: patchCount })}
          loading="lazy"
          width={THUMB_SIZE}
          height={THUMB_SIZE}
          onError={() => setFailed(true)}
        />
      ) : (
        <div className="gallery-tile__image gallery-tile__image--missing screening-caption muted">
          {t("gallery.image_unavailable")}
        </div>
      )}
      <div className="gallery-tile__rank">
        <span className="gallery-tile__rank-no">#{countText(entry.rank, lang)}</span>
        <span className="screening-caption muted">{t("gallery.rank_pct", { pct: rankPctText(entry.rank_pct, lang) })}</span>
      </div>
      <div className="gallery-tile__coords screening-caption muted">
        {t("gallery.coords", { x: countText(entry.x_level0, lang), y: countText(entry.y_level0, lang) })}
      </div>
      <button type="button" className="processing-btn gallery-tile__show" data-testid={showTestId(section, entry.rank)} onClick={onShow}>
        {t("gallery.show_in_viewer")}
      </button>
    </li>
  );
}

export function TopPatchGallery({ summary, inferenceId, onShowInViewer, focusedRank, texts }: TopPatchGalleryProps) {
  const t = useT();
  const [lang] = useLang();
  const [sent, setSent] = useState<string | null>(null);
  const [trackedId, setTrackedId] = useState(inferenceId);
  // Reset during render so a mark from the previous inference is never painted for the new one.
  if (trackedId !== inferenceId) {
    setTrackedId(inferenceId);
    setSent(null);
  }

  const top = summary.top_k.slice(0, MAX_TOP);
  const bottom = summary.bottom_k.slice(0, MAX_BOTTOM);
  const overlap = summary.patch_count <= top.length + bottom.length;
  const note = safetyText(texts, "gallery_note");
  const contribution = summary.contribution_top;

  const renderTiles = (entries: PatchRankEntry[], section: Section, testId?: string) => (
    <ul className="gallery-grid" data-testid={testId}>
      {entries.map((entry) => {
        const key = tileKey(section, entry.rank);
        const current =
          section.kind === "top" && focusedRank !== undefined ? focusedRank === entry.rank : sent === key;
        return (
          <Tile
            key={`${inferenceId}:${key}`}
            entry={entry}
            section={section}
            inferenceId={inferenceId}
            patchCount={summary.patch_count}
            current={current}
            t={t}
            lang={lang}
            onShow={() => {
              setSent(key);
              onShowInViewer({
                x: entry.x_level0,
                y: entry.y_level0,
                width: entry.width_level0,
                height: entry.height_level0,
              });
            }}
          />
        );
      })}
    </ul>
  );

  const classTabs = contribution
    ? Object.entries(contribution).map(([cls, entries]) => ({
        id: cls,
        label: t("gallery.supports_tab", { class: cls }),
        panel: renderTiles(entries.slice(0, MAX_BOTTOM), { kind: "contribution", cls }),
      }))
    : [];

  return (
    <section className="gallery" data-testid="gallery-section">
      <h3 className="gallery__title">{t("gallery.title")}</h3>
      <p className="screening-caption muted gallery__note" data-testid="gallery-note">
        {note ?? t("screening.texts_unavailable")}
        {note !== null && lang === "vi" && (texts?.unverified_keys ?? []).includes("gallery_note") && <UnverifiedMark />}
      </p>

      {renderTiles(top, { kind: "top" }, "gallery")}

      {classTabs.length > 0 && (
        <div className="gallery__contribution" data-testid="gallery-contribution-tabs">
          <Tabs
            tabs={classTabs}
            defaultId={classTabs[0].id}
            variant="compact"
            ariaLabel={t("gallery.title")}
            testIdPrefix="gallery-contrib"
          />
        </div>
      )}

      <details className="analysis-details gallery__least" data-testid="gallery-least">
        <summary>{t("gallery.least")}</summary>
        {overlap && <p className="screening-caption muted gallery__overlap">{t("gallery.least_overlap_note")}</p>}
        {renderTiles(bottom, { kind: "least" })}
      </details>
    </section>
  );
}
