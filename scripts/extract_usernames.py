import argparse
import csv
from pathlib import Path


def extract_usernames(input_csv: Path, output_csv: Path) -> int:
    """Write rows with available usernames as SNo,username."""
    count = 0

    with input_csv.open("r", newline="", encoding="utf-8") as infile, output_csv.open(
        "w", newline="", encoding="utf-8"
    ) as outfile:
        reader = csv.DictReader(infile)
        writer = csv.writer(outfile)
        writer.writerow(["SNo", "username"])

        for row in reader:
            username = (row.get("username") or "").strip()
            if username:
                count += 1
                writer.writerow([count, username])

    return count


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a CSV with serial numbers and usernames."
    )
    parser.add_argument(
        "--input",
        default="members.csv",
        help="Path to source members CSV (default: members.csv)",
    )
    parser.add_argument(
        "--output",
        default="usernames.csv",
        help="Path to output CSV (default: usernames.csv)",
    )
    args = parser.parse_args()

    input_csv = Path(args.input)
    output_csv = Path(args.output)

    if not input_csv.exists():
        raise FileNotFoundError(f"Input file not found: {input_csv}")

    written = extract_usernames(input_csv, output_csv)
    print(f"Done. Wrote {written} usernames to {output_csv}")


if __name__ == "__main__":
    main()
