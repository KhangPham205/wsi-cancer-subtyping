import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";

/** localStorage key holding the active right-column tab (D-33). */
export const RIGHT_TAB_STORAGE_KEY = "wsi.rightTab";

export interface TabSpec {
  id: string;
  label: string;
  panel: ReactNode;
}

export interface TabsProps {
  tabs: readonly TabSpec[];
  /** When omitted the selection is not persisted (the gallery's compact contribution tabs). */
  storageKey?: string;
  defaultId: string;
  /** `main` is the 32px sticky bar; `compact` is the 28px, non-sticky strip. */
  variant?: "main" | "compact";
  ariaLabel: string;
  /** Prefix of the `<prefix>-tab-<id>` / `<prefix>-panel-<id>` test ids. */
  testIdPrefix?: string;
  /**
   * External tab request (20E-01 U3: the workflow stepper). When the nonce changes to a value not
   * seen before and the id names a rendered tab, the tab is selected; the uncontrolled behaviour
   * (clicks, keyboard, persisted storage) is otherwise unchanged.
   */
  selectRequest?: { id: string; nonce: number } | null;
}

/** Stored id, accepted only when it names a rendered tab; any storage failure or unknown value yields the default (T-10-19-01). */
function readStoredId(storageKey: string | undefined, ids: readonly string[], defaultId: string): string {
  if (!storageKey) {
    return defaultId;
  }
  try {
    const stored = window.localStorage.getItem(storageKey);
    return stored !== null && ids.includes(stored) ? stored : defaultId;
  } catch {
    return defaultId;
  }
}

/**
 * WAI-ARIA tabs (D-33): tablist/tab/tabpanel roles, aria-selected/aria-controls, roving tabIndex and
 * ArrowLeft/ArrowRight/Home/End with focus following selection. Every panel stays mounted and the inactive ones carry the
 * `hidden` attribute, so a child's polling and local state survive tab switches.
 */
export function Tabs({ tabs, storageKey, defaultId, variant = "main", ariaLabel, testIdPrefix = "right", selectRequest = null }: TabsProps) {
  const baseId = useId();
  const ids = tabs.map((tab) => tab.id);
  const fallbackId = ids.includes(defaultId) ? defaultId : (ids[0] ?? defaultId);
  const [selected, setSelected] = useState<string>(() => readStoredId(storageKey, ids, fallbackId));
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const lastRequestRef = useRef<number | null>(null);
  // A stored or previously selected id can stop being rendered (a tab removed later); fall back rather than show nothing.
  const activeId = ids.includes(selected) ? selected : fallbackId;

  const select = useCallback(
    (id: string, moveFocus: boolean) => {
      setSelected(id);
      if (storageKey) {
        try {
          window.localStorage.setItem(storageKey, id);
        } catch {
          // Persistence is best effort; the in-memory selection still applies.
        }
      }
      if (moveFocus) {
        tabRefs.current[id]?.focus();
      }
    },
    [storageKey],
  );

  // External tab request (the workflow stepper): a fresh nonce selects the named tab.
  useEffect(() => {
    if (selectRequest === null || lastRequestRef.current === selectRequest.nonce) {
      return;
    }
    lastRequestRef.current = selectRequest.nonce;
    if (ids.includes(selectRequest.id)) {
      select(selectRequest.id, false);
    }
  }, [selectRequest, ids, select]);

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {    if (tabs.length === 0) {
      return;
    }
    const index = Math.max(0, ids.indexOf(activeId));
    let next: number;
    switch (event.key) {
      case "ArrowRight":
        next = (index + 1) % tabs.length;
        break;
      case "ArrowLeft":
        next = (index - 1 + tabs.length) % tabs.length;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = tabs.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    select(tabs[next].id, true);
  };

  const tabDomId = (id: string) => `${baseId}-tab-${id}`;
  const panelDomId = (id: string) => `${baseId}-panel-${id}`;
  const compact = variant === "compact";

  return (
    <div className={compact ? "tabs tabs--compact" : "tabs"}>
      <div role="tablist" aria-label={ariaLabel} className={compact ? "tabs__list tabs__list--compact" : "tabs__list"}>
        {tabs.map((tab) => {
          const isActive = tab.id === activeId;
          return (
            <button
              key={tab.id}
              ref={(node) => {
                tabRefs.current[tab.id] = node;
              }}
              type="button"
              role="tab"
              id={tabDomId(tab.id)}
              className={compact ? "tabs__tab tabs__tab--compact" : "tabs__tab"}
              data-testid={`${testIdPrefix}-tab-${tab.id}`}
              aria-selected={isActive}
              aria-controls={panelDomId(tab.id)}
              tabIndex={isActive ? 0 : -1}
              onClick={() => select(tab.id, false)}
              onKeyDown={onKeyDown}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
      {tabs.map((tab) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={panelDomId(tab.id)}
          className="tabs__panel"
          data-testid={`${testIdPrefix}-panel-${tab.id}`}
          aria-labelledby={tabDomId(tab.id)}
          hidden={tab.id !== activeId}
        >
          {tab.panel}
        </div>
      ))}
    </div>
  );
}
