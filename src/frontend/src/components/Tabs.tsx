import { useId, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";

export interface TabSpec {
  id: string;
  label: string;
  panel: ReactNode;
}

export interface TabsProps {
  tabs: readonly TabSpec[];
  defaultId: string;
  /** `main` is the 32px sticky bar; `compact` is the 28px, non-sticky strip. */
  variant?: "main" | "compact";
  ariaLabel: string;
  /** Prefix of the `<prefix>-tab-<id>` / `<prefix>-panel-<id>` test ids. */
  testIdPrefix?: string;
  /** Controlled selection (the workspace, where the URL decides): give both. Without them the tabs keep their own selection. */
  activeId?: string;
  onSelect?: (id: string) => void;
  /** Shown between the tab list and the open panel, whichever tab is open. */
  notice?: ReactNode;
}

/**
 * WAI-ARIA tabs (D-33): tablist/tab/tabpanel roles, aria-selected/aria-controls, roving tabIndex and
 * ArrowLeft/ArrowRight/Home/End with focus following selection. Every panel stays mounted and the inactive ones carry the
 * `hidden` attribute, so a child's polling and local state survive tab switches.
 */
export function Tabs({ tabs, defaultId, variant = "main", ariaLabel, testIdPrefix = "right", activeId: controlledId, onSelect, notice }: TabsProps) {
  const baseId = useId();
  const ids = tabs.map((tab) => tab.id);
  const fallbackId = ids.includes(defaultId) ? defaultId : (ids[0] ?? defaultId);
  const [ownId, setOwnId] = useState<string>(fallbackId);
  const selected = controlledId ?? ownId;
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  // A previously selected id can stop being rendered (a tab removed later); fall back rather than show nothing.
  const activeId = ids.includes(selected) ? selected : fallbackId;

  const select = (id: string, moveFocus: boolean) => {
    if (id !== activeId) {
      setOwnId(id);
      onSelect?.(id);
    }
    if (moveFocus) {
      tabRefs.current[id]?.focus();
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (tabs.length === 0) {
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
      {notice}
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
