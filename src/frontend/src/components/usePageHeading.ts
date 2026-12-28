import { useEffect, useRef } from "react";
import { useNavigationType } from "react-router-dom";

/**
 * Per-page document title and focus. After an in-app navigation the page heading takes focus, so keyboard and screen-reader
 * users land on the new page; the first load and Back/Forward (navigation type POP) leave focus to the browser.
 * Give the returned ref to the page's `<h1 tabIndex={-1}>`.
 */
export function usePageHeading(title: string) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const navigationType = useNavigationType();
  const mountedBy = useRef(navigationType);

  useEffect(() => {
    document.title = title;
  }, [title]);

  useEffect(() => {
    if (mountedBy.current !== "POP") headingRef.current?.focus();
  }, []);

  return headingRef;
}
