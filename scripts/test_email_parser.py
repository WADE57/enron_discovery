import tempfile
import unittest
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

import pandas as pd

from scripts.email_parser import parse_email_message
from scripts.parse_emails import export_maildir_to_csv


class EmailParserTests(unittest.TestCase):
    def test_decodes_declared_charset_without_dropping_characters(self):
        raw_message = (
            b"Content-Type: text/plain; charset=iso-8859-1\r\n"
            b"Content-Transfer-Encoding: 8bit\r\n\r\n"
            b"Caf\xe9\r\n"
        )
        message = BytesParser(policy=policy.default).parsebytes(raw_message)

        self.assertEqual(
            parse_email_message(message)["body"],
            "Caf\N{LATIN SMALL LETTER E WITH ACUTE}",
        )

    def test_extracts_plain_body_and_mime_attachment(self):
        message = EmailMessage(policy=policy.default)
        message["Subject"] = "Message de test"
        message.set_content("Corps texte.")
        message.add_alternative("<p>Version HTML</p>", subtype="html")
        message.add_attachment(
            b"document",
            maintype="application",
            subtype="octet-stream",
            filename="document.bin",
        )

        parsed = parse_email_message(message)

        self.assertEqual(parsed["body"], "Corps texte.")
        self.assertEqual(
            parsed["attachments"],
            [
                {
                    "filename": "document.bin",
                    "content_type": "application/octet-stream",
                    "size": len(b"document"),
                }
            ],
        )

    def test_pandas_export_writes_batches_and_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory) / "maildir"
            root.mkdir()
            source = EmailMessage(policy=policy.default)
            source["From"] = "alice@example.com"
            source["Message-ID"] = "<one@example.com>"
            source.set_content("Contenu.")
            (root / "one.eml").write_bytes(source.as_bytes())
            output = Path(temporary_directory) / "data" / "emails.csv"

            errors = export_maildir_to_csv(root, output, batch_size=1)
            dataframe = pd.read_csv(output)

        self.assertEqual(errors, 0)
        self.assertEqual(len(dataframe), 1)
        self.assertEqual(dataframe.loc[0, "message_id"], "<one@example.com>")
        self.assertEqual(dataframe.loc[0, "body"], "Contenu.")


if __name__ == "__main__":
    unittest.main()
