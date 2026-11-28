import argparse
import json
import os
import sys
from pathlib import Path

import pandas as pd

from scripts.email_parser import parse_email_file


CSV_COLUMNS = [
    "from",
    "to",
    "cc",
    "bcc",
    "date",
    "subject",
    "message_id",
    "in_reply_to",
    "body",
    "attachments",
]
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def export_maildir_to_csv(maildir_path, output_path, batch_size=5000):
    maildir_path = Path(maildir_path)
    output_path = Path(output_path)
    if not maildir_path.is_dir():
        raise ValueError(f"Corpus introuvable : {maildir_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    errors = 0
    batch = []
    first_batch = True

    with output_path.open("w", encoding="utf-8", newline="") as output:
        for root, directories, filenames in os.walk(maildir_path):
            directories.sort()
            for filename in sorted(filenames):
                file_path = Path(root) / filename
                try:
                    row = parse_email_file(file_path)
                    row["attachments"] = json.dumps(
                        row["attachments"], ensure_ascii=False
                    )
                    batch.append(row)
                except (OSError, ValueError, UnicodeError) as error:
                    errors += 1
                    print(f"Erreur de parsing {file_path}: {error}", file=sys.stderr)
                    continue

                if len(batch) >= batch_size:
                    pd.DataFrame.from_records(batch, columns=CSV_COLUMNS).to_csv(
                        output, index=False, header=first_batch
                    )
                    first_batch = False
                    batch.clear()

        if batch:
            pd.DataFrame.from_records(batch, columns=CSV_COLUMNS).to_csv(
                output, index=False, header=first_batch
            )
        elif first_batch:
            pd.DataFrame(columns=CSV_COLUMNS).to_csv(output, index=False)

    return errors


def main():
    parser = argparse.ArgumentParser(
        description="Extraire le corpus .eml dans un CSV traité par lots avec Pandas."
    )
    parser.add_argument(
        "--path", default=PROJECT_ROOT / "maildir", help="Racine du corpus .eml"
    )
    parser.add_argument(
        "--output",
        default=PROJECT_ROOT / "data" / "emails.csv",
        help="Chemin du CSV de sortie",
    )
    args = parser.parse_args()

    errors = export_maildir_to_csv(args.path, args.output)
    print(f"CSV créé : {args.output} (erreurs de parsing : {errors})")


if __name__ == "__main__":
    main()
