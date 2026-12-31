import argparse
import csv
import json
import re
from pathlib import Path

REPO_CSV_CANDIDATES = [
    Path("data/xbox_upcs.csv"),
    Path.home() / "Documents" / "GitHub" / "xbox-game-upcs" / "data" / "xbox_upcs.csv",
]

BACKUP_JSON_CANDIDATES = [
    Path("DiscVault_Lossless_Backup.json"),
    Path.home() / "Desktop" / "DiscVault_Lossless_Backup.json",
]

PLATFORM_MAP = {
    "X1": "X1",
    "XS": "XS",
    "X1/XS": "X1_XS",
    "X1_XS": "X1_XS",
    "360 BC": "X360_BC",
    "X360_BC": "X360_BC",
    "OG BC": "OG_XBOX_BC",
    "OG_XBOX_BC": "OG_XBOX_BC",
}

SCHEMA_COLS = [
    "barcode",
    "format",
    "title",
    "edition",
    "region",
    "platform",
    "ms_product_id",
    "release_year",
    "d2d_status",
]

EDITION_REGION_RE = re.compile(r"^(.*?)\s*\(([^()]+)\)\s*$")
MS_ID_RE = re.compile(r"/([A-Z0-9]{12})(?:$|[/?#|])")
FORMAT_BY_LEN = {8: "EAN-8", 12: "UPC-A", 13: "EAN-13", 14: "GTIN-14"}


def valid_gtin(code: str) -> bool:
    if not code.isdigit() or len(code) not in FORMAT_BY_LEN:
        return False
    payload = code[:-1]
    check = int(code[-1])
    total = sum(
        int(d) * (3 if i % 2 == 0 else 1)
        for i, d in enumerate(reversed(payload))
    )
    return ((10 - (total % 10)) % 10) == check


def canonicalize_barcode(raw: str) -> tuple[str, str]:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 13 and digits.startswith("0") and valid_gtin(digits[1:]):
        digits = digits[1:]
    elif len(digits) == 11 and valid_gtin("0" + digits):
        digits = "0" + digits
    return digits, FORMAT_BY_LEN.get(len(digits), "")


def infer_region(code: str) -> str:
    if len(code) == 13:
        p2 = int(code[:2])
        if (30 <= p2 <= 37) or (40 <= p2 <= 44) or p2 in {50, 54, 57, 70, 73, 76, 80, 81, 82, 83, 84, 87}:
            return "EU"
        if p2 in {45, 49}:
            return "JP"
        if p2 == 93:
            return "AU"
        return "INTL"
    return "NA"


def parse_edition_region(raw_edition: str, code: str) -> tuple[str, str]:
    text = (raw_edition or "").strip()
    if not text:
        return "Standard", infer_region(code)
    match = EDITION_REGION_RE.match(text)
    if match:
        edition = match.group(1).strip() or "Standard"
        region = match.group(2).strip()
        if " - " in region:
            reg_part, note_part = region.split(" - ", 1)
            edition = f"{edition} ({note_part.strip()})"
            region = reg_part.strip()
        return edition, region
    return text, infer_region(code)


def extract_ms_id(source_urls_pipe: str) -> str:
    for url in (source_urls_pipe or "").split("|"):
        match = MS_ID_RE.search(url.strip())
        if match:
            return match.group(1)
    return ""


def find_existing(paths: list[Path], explicit: str | None) -> Path | None:
    if explicit:
        p = Path(explicit)
        return p if p.exists() else None
    for p in paths:
        if p.exists():
            return p
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge manual DiscVault CSV exports into data/xbox_upcs.csv.")
    parser.add_argument("--input", required=True, help="Path to DiscVault CSV dump (e.g., xbox_upcs_new.csv).")
    parser.add_argument("--repo-csv", default=None, help="Path to data/xbox_upcs.csv (auto-detected by default).")
    parser.add_argument("--backup", default=None, help="Optional DiscVault_Lossless_Backup.json for metadata enrichment.")
    parser.add_argument("--review-out", default="discvault_upcitemdb_review.csv", help="Where to save quarantined UPCitemdb rows.")
    parser.add_argument("--apply", action="store_true", help="Append new verified rows into data/xbox_upcs.csv.")
    args = parser.parse_args()

    input_csv = Path(args.input)
    if not input_csv.exists():
        raise FileNotFoundError(f"Input file not found: {input_csv}")

    repo_csv = find_existing(REPO_CSV_CANDIDATES, args.repo_csv)
    if not repo_csv:
        raise FileNotFoundError("Could not locate data/xbox_upcs.csv. Run from repo root or pass --repo-csv.")

    with repo_csv.open("r", encoding="utf-8", newline="") as f:
        existing_rows = list(csv.DictReader(f))

    existing_codes = {r["barcode"].strip() for r in existing_rows}
    existing_by_title = {}
    existing_variants = set()
    for r in existing_rows:
        tkey = r["title"].strip().lower()
        if tkey and tkey not in existing_by_title:
            existing_by_title[tkey] = r
        existing_variants.add((
            tkey,
            r["region"].strip().lower(),
            r["edition"].strip().lower(),
            r["platform"].strip().lower(),
        ))

    backup_games_by_title = {}
    backup_path = find_existing(BACKUP_JSON_CANDIDATES, args.backup)
    if backup_path:
        backup_data = json.loads(backup_path.read_text(encoding="utf-8"))
        for g in backup_data.get("games", []):
            title = (g.get("title") or "").strip()
            if title:
                backup_games_by_title[title.lower()] = g
        print(f"Loaded metadata lookup from {backup_path} ({len(backup_games_by_title)} games)")
    else:
        print("No DiscVault JSON backup found; falling back to existing repo rows for metadata.")

    with input_csv.open("r", encoding="utf-8-sig", newline="") as f:
        incoming = list(csv.DictReader(f))

    to_add = []
    quarantined_api = []
    invalid_codes = []
    duplicate_variant_warnings = []
    seen_new_codes = set()
    already_in_repo = 0

    for row in incoming:
        code, fmt = canonicalize_barcode(row.get("upc", ""))
        title = (row.get("title") or "").strip()
        source = (row.get("source") or "").strip()

        if not valid_gtin(code):
            invalid_codes.append((row.get("upc", ""), title, source))
            continue

        if code in existing_codes or code in seen_new_codes:
            already_in_repo += 1
            continue

        raw_plat = (row.get("platform") or "").strip()
        platform = PLATFORM_MAP.get(raw_plat, raw_plat)
        edition, region = parse_edition_region(row.get("edition", ""), code)

        # Enrich ms_product_id, release_year, and d2d_status from backup JSON or existing repo rows
        meta_game = backup_games_by_title.get(title.lower(), {})
        meta_repo = existing_by_title.get(title.lower(), {})

        ms_product_id = extract_ms_id(meta_game.get("sourceUrlsPipe", "")) or meta_repo.get("ms_product_id", "")
        release_year = str(meta_game.get("releaseYear") or "") or meta_repo.get("release_year", "")
        d2d_status = meta_game.get("discToDigital") or meta_repo.get("d2d_status") or "UNKNOWN"

        mapped = {
            "barcode": code,
            "format": fmt,
            "title": title,
            "edition": edition,
            "region": region,
            "platform": platform,
            "ms_product_id": ms_product_id,
            "release_year": release_year,
            "d2d_status": d2d_status,
        }

        if source.lower() != "discvault":
            mapped["source"] = source
            quarantined_api.append(mapped)
            continue

        seen_new_codes.add(code)
        vkey = (title.lower(), region.lower(), edition.lower(), platform.lower())
        if vkey in existing_variants:
            duplicate_variant_warnings.append(mapped)
        to_add.append(mapped)

    print(f"\nInput rows inspected:       {len(incoming)}")
    print(f"Already in repo (skipped):  {already_in_repo}")
    print(f"New manual DiscVault rows:  {len(to_add)}")
    print(f"Quarantined non-DiscVault:  {len(quarantined_api)} (saved to {args.review_out})")
    if invalid_codes:
        print(f"Invalid GTINs skipped:      {len(invalid_codes)} -> {invalid_codes[:5]}")

    if to_add:
        print("\nNew DiscVault rows ready to merge:")
        for item in to_add:
            print(
                f"  {item['barcode']} | {item['platform']:<7} | {item['region']:<4} | "
                f"{item['title']} [{item['edition']}] | ms_id={item['ms_product_id'] or 'NONE'} | yr={item['release_year'] or 'NONE'}"
            )

    if duplicate_variant_warnings:
        print(
            f"\nNote: {len(duplicate_variant_warnings)} new row(s) share the same title/region/edition/platform "
            "as an existing barcode in your repo (often bilingual Canadian or reprint variants). "
            "They are still valid to merge, or you can update their edition labels in data/xbox_upcs.csv:"
        )
        for item in duplicate_variant_warnings:
            print(f"  {item['barcode']} | {item['title']} [{item['edition']}] ({item['region']}, {item['platform']})")

    if quarantined_api:
        review_path = Path(args.review_out)
        with review_path.open("w", encoding="utf-8", newline="\n") as f:
            writer = csv.DictWriter(f, fieldnames=SCHEMA_COLS + ["source"], lineterminator="\n")
            writer.writeheader()
            writer.writerows(quarantined_api)

    if args.apply and to_add:
        with repo_csv.open("w", encoding="utf-8", newline="\n") as f:
            writer = csv.DictWriter(f, fieldnames=SCHEMA_COLS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(existing_rows + to_add)
        print(f"\nAppended {len(to_add)} new rows to {repo_csv}.")
        print("Next step: run 'python scripts/validate.py --fix' to sort the CSV and rebuild data/xbox_upcs.json.")


if __name__ == "__main__":
    main()