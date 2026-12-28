# Xbox Game UPC Database

An open, clean, community-maintained mapping of retail barcodes (UPC-A / EAN-13) for physical Xbox One, Xbox Series X|S, and backward-compatible Xbox 360 games.

## Data Files

Both files contain identical records, sorted deterministically by `title`, `region`, `edition`, and `barcode`:

- `data/xbox_upcs.csv` (primary source of truth)
- `data/xbox_upcs.json` (generated JSON mirror)

## Schema

| Column | Type | Description |
| :--- | :--- | :--- |
| `barcode` | string | Raw digits with leading zeros preserved (8, 12, 13, or 14 digits) |
| `format` | string | `UPC-A`, `EAN-13`, `EAN-8`, or `GTIN-14` |
| `title` | string | Canonical game title |
| `edition` | string | Retail pressing or edition (for example `Standard`, `Day One Edition`, `Gold Edition`) |
| `region` | string | Release region code (for example `NA`, `US`, `CA`, `EU`, `UK`, `JP`, `AU`) |
| `platform` | string | Disc platform (`X1`, `XS`, `X1_XS`, `X360_BC`) |
| `ms_product_id` | string | 12-character Microsoft Store Product ID |
| `release_year` | integer | Original release year |
| `d2d_status` | string | Optional Disc-to-Digital status snapshot (`YES`, `NO`, `PARTIAL`, `UNKNOWN`) |

> Note: Spreadsheet apps like Excel will strip leading zeros from North American UPC-A codes if you open and re-save the CSV directly. Edit `data/xbox_upcs.csv` in a plain text editor or format the `barcode` column as text.

## Contributing

Pull requests for missing discs, regional variants, and reprint editions are welcome. Edit `data/xbox_upcs.csv`, then run `python scripts/validate.py --fix` locally to sort the CSV and rebuild `data/xbox_upcs.json`. All pull requests are automatically checked for valid GTIN check digits, duplicate entries, and deterministic sorting.

## License

The dataset in `data/` is dedicated to the public domain under **CC0 1.0 Universal**. Validation scripts in `scripts/` are licensed under the **MIT License**.
