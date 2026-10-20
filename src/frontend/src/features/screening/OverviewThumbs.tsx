import { useState } from "react";
import type { ReactNode } from "react";
import { safetyText, useLang, useT } from "../../i18n";
import { overviewUrl } from "../../services/api";
import type { HeatmapParams, SafetyTextsPayload } from "../../services/api";
import { UnverifiedMark } from "./UnverifiedMark";

/**
 * The Fig. 8 "Original + Heatmap" pair: two overview thumbnails side by side (D-40, XAI-02).
 *
 * - Both images come only from `overviewUrl` (inference-id guard, T-10-25-02) at max_size 512 and are `loading="lazy"` (T-10-25-03).
 *   The heatmap variant follows the current heatmap parameters; a contribution layer always asks for the rank scale, as the viewer
 *   overlay does (the backend ignores the scale there).
 * - `overview-heatmap-caption` carries the backend `heatmap_caption` safety text ("association, not localisation") directly under
 *   the heatmap image (R-19, T-10-25-01). It is never truncated. Without that text no heatmap image is rendered at all: the slot
 *   shows the unavailable box with `screening.texts_unavailable` (WR-FS-01).
 * - Each image has its own failure fallback (a `.analysis-unavailable` box); the other one stays. An unavailable heatmap
 *   (`heatmapAvailable` false) leaves the original in place and shows the box in the heatmap slot.
 * - Both boxes reserve the aspect ratio of the first image that loads (a `--bg` placeholder until then), so loading causes no layout shift.
 */

export interface OverviewThumbsProps {
  inferenceId: string;
  heatmapAvailable: boolean;
  params: HeatmapParams;
  texts: SafetyTextsPayload | null;
}

const MAX_SIZE = 512;
/** Aspect ratio of the placeholder until a real image reports its size. */
const DEFAULT_ASPECT = "4 / 3";

/** The thumbnail URL, or null when the inference id is not acceptable (the slot then shows its unavailable box). */
function safeUrl(inferenceId: string, options: Parameters<typeof overviewUrl>[1]): string | null {
  try {
    return overviewUrl(inferenceId, options);
  } catch {
    return null;
  }
}

interface SlotProps {
  testId: string;
  label: string;
  url: string | null;
  alt: string;
  aspect: string;
  failedUrl: string | null;
  unavailableText: string;
  onFail: (url: string) => void;
  onLoaded: (image: HTMLImageElement) => void;
  children?: ReactNode;
}

function Slot({ testId, label, url, alt, aspect, failedUrl, unavailableText, onFail, onLoaded, children }: SlotProps) {
  const showImage = url !== null && failedUrl !== url;
  return (
    <figure className="overview__slot" data-testid={testId}>
      <figcaption className="overview__label screening-caption muted">{label}</figcaption>
      {showImage ? (
        <div className="overview__box" style={{ aspectRatio: aspect }}>
          <img
            className="overview__image"
            src={url}
            alt={alt}
            loading="lazy"
            onLoad={(event) => onLoaded(event.currentTarget)}
            onError={() => onFail(url)}
          />
        </div>
      ) : (
        <div className="analysis-unavailable overview__unavailable">{unavailableText}</div>
      )}
      {showImage && children}
    </figure>
  );
}

export function OverviewThumbs({ inferenceId, heatmapAvailable, params, texts }: OverviewThumbsProps) {
  const t = useT();
  const [lang] = useLang();
  const [aspect, setAspect] = useState<string | null>(null);
  const [failedOriginal, setFailedOriginal] = useState<string | null>(null);
  const [failedHeatmap, setFailedHeatmap] = useState<string | null>(null);

  const layer = params.layer ?? "attention";
  const originalUrl = safeUrl(inferenceId, { variant: "original", maxSize: MAX_SIZE });
  // R-19, WR-FS-01: no heatmap pixels without the heatmap_caption safety text; a missing caption leaves the slot unavailable.
  const caption = safetyText(texts, "heatmap_caption");
  const captionPresent = caption !== null && caption.length > 0;
  const heatmapUrl = heatmapAvailable && captionPresent
    ? safeUrl(inferenceId, {
        variant: "heatmap",
        maxSize: MAX_SIZE,
        layer,
        norm: layer === "attention" ? (params.norm ?? "rank") : "rank",
        topPct: params.topPct ?? 100,
      })
    : null;

  const onLoaded = (image: HTMLImageElement) => {
    if (aspect === null && image.naturalWidth > 0 && image.naturalHeight > 0) {
      setAspect(`${image.naturalWidth} / ${image.naturalHeight}`);
    }
  };

  const boxAspect = aspect ?? DEFAULT_ASPECT;

  return (
    <section className="overview" data-testid="overview-thumbs">
      <div className="overview__pair">
        <Slot
          testId="overview-original"
          label={t("overview.original")}
          url={originalUrl}
          alt={t("overview.alt.original")}
          aspect={boxAspect}
          failedUrl={failedOriginal}
          unavailableText={t("overview.unavailable")}
          onFail={setFailedOriginal}
          onLoaded={onLoaded}
        />
        <Slot
          testId="overview-heatmap"
          label={t("overview.heatmap")}
          url={heatmapUrl}
          alt={t("overview.alt.heatmap")}
          aspect={boxAspect}
          failedUrl={failedHeatmap}
          unavailableText={heatmapAvailable && !captionPresent ? t("screening.texts_unavailable") : t("overview.unavailable")}
          onFail={setFailedHeatmap}
          onLoaded={onLoaded}
        >
          <p className="overview__caption screening-caption" data-testid="overview-heatmap-caption">
            {caption}
            {lang === "vi" && (texts?.unverified_keys ?? []).includes("heatmap_caption") && <UnverifiedMark />}
          </p>
        </Slot>
      </div>
    </section>
  );
}
