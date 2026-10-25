"""Vietnamese review packet builder plus record writer (Phase 15, D-68, D-69).

``build`` writes ``packet.md`` plus ``packet.csv`` with the columns
``item_id,file,key,context,en,vi_current,verdict,vi_proposed,note`` under the
given (git-ignored) output directory — one row per scoped string, so the
reviewer sees every VI string with its EN source. ``apply`` consumes the
returned CSV plus the reviewer identity and writes the hash-bound record
``knowledge/reviews/language/vi_wording_v1.yaml`` (schema ``vi-review/1.0``),
flipping the scoped YAMLs to ``reviewed`` with ``review_record`` pointers.

Only ``build`` runs before a reviewer is named; ``apply`` needs the returned
verdict CSV (Q-F). Version bumps under the Phase 13 pin rule happen at apply
time by the release process, not here.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]

SCHEMA = "vi-review/1.0"
CSV_COLUMNS = (
    "item_id", "file", "key", "context", "en", "vi_current",
    "verdict", "vi_proposed", "note",
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _flatten_texts(mapping: Any, prefix: str, flat: dict[str, str]) -> None:
    if isinstance(mapping, dict):
        for key, value in mapping.items():
            _flatten_texts(value, f"{prefix}.{key}" if prefix else str(key), flat)
    elif isinstance(mapping, str):
        flat[prefix] = mapping


def _scoped_items(scope: dict[str, Any], frontend_export: dict[str, Any]) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for entry in scope["files"]:
        path = str(entry["path"])
        context = str(entry.get("context", ""))
        kind = str(entry["kind"])
        if kind == "ts-catalogue":
            en = frontend_export["en"]
            vi = frontend_export["vi"]
            for key in sorted(vi):
                items.append({
                    "file": path, "key": key, "context": context,
                    "en": str(en.get(key, "")), "vi_current": str(vi.get(key, "")),
                })
        elif kind == "text-set":
            vi_data = yaml.safe_load((REPO_ROOT / path).read_text(encoding="utf-8"))
            en_path = path.replace(".vi.yaml", ".en.yaml")
            en_data = yaml.safe_load((REPO_ROOT / en_path).read_text(encoding="utf-8"))
            vi_flat: dict[str, str] = {}
            en_flat: dict[str, str] = {}
            _flatten_texts(vi_data.get("texts", {}), "", vi_flat)
            _flatten_texts(en_data.get("texts", {}), "", en_flat)
            for key in sorted(vi_flat):
                items.append({
                    "file": path, "key": key, "context": context,
                    "en": en_flat.get(key, ""), "vi_current": vi_flat.get(key, ""),
                })
        elif kind == "suggested-questions":
            data = yaml.safe_load((REPO_ROOT / path).read_text(encoding="utf-8"))
            for question in data.get("questions", []):
                key = str(question.get("key", ""))
                items.append({
                    "file": path, "key": f"questions.{key}", "context": context,
                    "en": str(question.get("en", "")), "vi_current": str(question.get("vi", "")),
                })
        elif kind == "glossary":
            data = yaml.safe_load((REPO_ROOT / path).read_text(encoding="utf-8"))
            for term in data.get("terms", []):
                key = str(term.get("id", ""))
                note = "variants en=%s vi=%s" % (
                    "|".join(term.get("en_variants", []) or []),
                    "|".join(term.get("vi_variants", []) or []),
                )
                items.append({
                    "file": path, "key": f"terms.{key}", "context": context,
                    "en": str(term.get("en", "")), "vi_current": str(term.get("vi", "")),
                    "note": note,
                })
        else:
            raise ValueError(f"unknown scope kind {kind!r}.")
    for index, item in enumerate(items, start=1):
        item.setdefault("item_id", f"item_{index:04d}")
        item.setdefault("verdict", "")
        item.setdefault("vi_proposed", "")
        item.setdefault("note", item.get("note", ""))
    return items


def cmd_build(args: argparse.Namespace) -> int:
    scope = yaml.safe_load(Path(args.scope).read_text(encoding="utf-8"))
    frontend_export = json.loads(Path(args.frontend_export).read_text(encoding="utf-8"))
    items = _scoped_items(scope, frontend_export)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "packet.csv", "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CSV_COLUMNS))
        writer.writeheader()
        writer.writerows(items)
    lines = [
        "# Vietnamese wording review packet v1 (Phase 15, UI-05, Q-F)",
        "",
        "Every scoped VI string with its EN source. Fill `verdict` per row",
        "(`ok` keeps `vi_current`, `change` takes `vi_proposed`, `reject`",
        "drops the string from reviewed use) and return the CSV.",
        "",
        f"Items: {len(items)}",
        f"Scope: {args.scope} (sha256 {_sha(Path(args.scope))})",
        "",
    ]
    current: str | None = None
    for item in items:
        if item["file"] != current:
            current = item["file"]
            lines += ["", f"## {current}", ""]
        lines.append(f"### {item['item_id']} `{item['key']}`")
        lines.append(f"EN: {item['en']}")
        lines.append(f"VI now: {item['vi_current']}")
        lines.append("")
    (out / "packet.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {len(items)} items to {out}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    """Apply the returned verdict CSV and write the hash-bound record (D-69)."""
    packet_dir = Path(args.packet_dir)
    with open(packet_dir / "packet.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError("packet.csv holds no rows.")
    counts = {"ok": 0, "changed": 0, "rejected": 0}
    for row in rows:
        verdict = (row.get("verdict") or "").strip()
        if verdict == "ok":
            counts["ok"] += 1
        elif verdict == "change" and (row.get("vi_proposed") or "").strip():
            counts["changed"] += 1
        elif verdict == "reject":
            counts["rejected"] += 1
        else:
            raise ValueError(f"row {row.get('item_id')} has no usable verdict.")
    scope_path = REPO_ROOT / "experiments" / "i18n" / "vi_review_scope.yaml"
    scope = yaml.safe_load(scope_path.read_text(encoding="utf-8"))
    scope_files = []
    for entry in scope["files"]:
        target = REPO_ROOT / entry["path"]
        if entry["kind"] in ("text-set", "suggested-questions", "glossary"):
            _flip_yaml_review_status(target)
        scope_files.append({"path": entry["path"], "sha256_after": _sha(target)})
    packet_sha = _sha(packet_dir / "packet.csv")
    record = {
        "schema": SCHEMA,
        "reviewer": {"display": args.reviewer, "qualification": args.qualification},
        "reviewed_at": args.reviewed_at,
        "packet_sha256": packet_sha,
        "counts": counts,
        "scope": scope_files,
    }
    record_path = REPO_ROOT / "knowledge" / "reviews" / "language" / "vi_wording_v1.yaml"
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"wrote {record_path} counts={counts}")
    return 0


def _flip_yaml_review_status(target: Path) -> None:
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    if "review_status" in data:
        data["review_status"] = "reviewed"
    if "vi_review" in data:
        data["vi_review"] = "REVIEWED"
    if isinstance(data.get("review"), dict):
        data["review"]["status"] = "reviewed"
    target.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="VI review packet builder (15-03 D-68/D-69).")
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("--scope", required=True)
    build.add_argument("--frontend-export", required=True)
    build.add_argument("--out", required=True)
    apply = sub.add_parser("apply")
    apply.add_argument("--packet-dir", required=True)
    apply.add_argument("--reviewer", required=True)
    apply.add_argument("--qualification", required=True)
    apply.add_argument("--reviewed-at", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "build":
        return cmd_build(args)
    return cmd_apply(args)


if __name__ == "__main__":
    raise SystemExit(main())
