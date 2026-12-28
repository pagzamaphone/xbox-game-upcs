import argparse
import csv
import json
import sys
from pathlib import Path

CSV_PATH = Path("data/xbox_upcs.csv")
JSON_PATH = Path("data/xbox_upcs.json")

EXPECTED_COLUMNS = [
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
VALID_PLATFORMS = {"X1", "XS", "X1_XS", "X360_BC", "OG_XBOX_BC", ""}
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


def sort_key(row: dict) -> tuple:
    return (
        row["title"].lower(),
        row["region"].lower(),
        row["edition"].lower(),
        row["barcode"],
        row["ms_product_id"],
    )


def to_json_rows(rows: list[dict]) -> list[dict]:
    out = []
    for row in rows:
        item = dict(row)
        year_str = item["release_year"].strip()
        item["release_year"] = int(year_str) if year_str.isdigit() else None
        out.append(item)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fix", action="store_true", help="Sort CSV and regenerate JSON.")
    args = parser.parse_args()

    errors = []
    with CSV_PATH.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != EXPECTED_COLUMNS:
            print(f"ERROR: Header mismatch. Expected {EXPECTED_COLUMNS}, got {reader.fieldnames}")
            return 1
        rows = [dict(r) for r in reader]

    seen_pairs = set()
    for idx, row in enumerate(rows, start=2):
        code = row["barcode"].strip()
        if not valid_gtin(code):
            errors.append(f"Line {idx}: invalid GTIN/check digit '{code}' ({row['title']})")
        else:
            expected_fmt = FORMAT_BY_LEN[len(code)]
            if row["format"] != expected_fmt:
                errors.append(f"Line {idx}: format '{row['format']}' does not match '{expected_fmt}' for {code}")

        if not row["title"].strip():
            errors.append(f"Line {idx}: missing title for {code}")

        if row["platform"] not in VALID_PLATFORMS:
            errors.append(f"Line {idx}: unexpected platform '{row['platform']}'")

        year_str = row["release_year"].strip()
        if year_str and (not year_str.isdigit() or len(year_str) != 4):
            errors.append(f"Line {idx}: invalid release_year '{year_str}' ({row['title']})")

        pair = (code, row["ms_product_id"] or row["title"].lower())
        if pair in seen_pairs:
            errors.append(f"Line {idx}: duplicate entry for barcode {code} ({row['title']})")
        seen_pairs.add(pair)

    if errors:
        for err in errors:
            print("ERROR:", err)
        return 1

    sorted_rows = sorted(rows, key=sort_key)
    expected_json = json.dumps(to_json_rows(sorted_rows), indent=2, ensure_ascii=False) + "\n"

    if args.fix:
        with CSV_PATH.open("w", encoding="utf-8", newline="\n") as f:
            writer = csv.DictWriter(f, fieldnames=EXPECTED_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(sorted_rows)
        with JSON_PATH.open("w", encoding="utf-8", newline="\n") as f:
            f.write(expected_json)
        print(f"Sorted {len(sorted_rows)} rows and regenerated {JSON_PATH}.")
        return 0

    if rows != sorted_rows:
        print("ERROR: data/xbox_upcs.csv is not sorted. Run: python scripts/validate.py --fix")
        return 1

    if not JSON_PATH.exists() or JSON_PATH.read_text(encoding="utf-8") != expected_json:
        print("ERROR: data/xbox_upcs.json is out of sync. Run: python scripts/validate.py --fix")
        return 1

    print(f"OK: {len(rows)} valid barcode rows verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())