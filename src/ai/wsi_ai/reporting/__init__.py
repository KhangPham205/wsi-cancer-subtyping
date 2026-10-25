"""Bilingual AI Screening Support Report pipeline (Phase 15, D-38..D-62).

API-safe modules (:mod:`snapshot`, :mod:`references`, :mod:`formatting`,
:mod:`text_parity`, :mod:`pdf_checks`, :mod:`paths`) import stdlib plus
pydantic plus :mod:`wsi_ai.privacy` only. Worker-only modules (:mod:`fonts`,
:mod:`fetcher`, :mod:`assets`, :mod:`renderer`, :mod:`render_weasy`,
:mod:`job`) may import Pillow, OpenSlide, Jinja2 and WeasyPrint (lazily).
"""
