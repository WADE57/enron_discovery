import re
from email import policy
from email.parser import BytesParser
from pathlib import Path


def clean_body(body):
    if not body:
        return ""
    body = body.strip()
    body = re.split(
        r"\n[- ]*Original Message[- ]*\n", body, flags=re.IGNORECASE
    )[0]
    body = re.split(r"\n--\s*\n", body)[0]

    disclaimer_patterns = [
        r"This e-mail.*?may contain confidential information.*",
        r"Ce message et toutes les pieces jointes sont confidentiels.*",
    ]
    for pattern in disclaimer_patterns:
        body = re.sub(pattern, "", body, flags=re.IGNORECASE | re.DOTALL)

    return body.strip()


def _decode_text_part(part):
    try:
        content = part.get_content()
        if isinstance(content, str):
            return content
    except (KeyError, LookupError, UnicodeError):
        pass

    payload = part.get_payload(decode=True)
    if payload is None:
        payload = part.get_payload()
    if isinstance(payload, str):
        return payload
    if not isinstance(payload, bytes):
        return ""

    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def extract_body(message):
    for part in message.walk():
        if part.is_multipart() or part.get_content_type() != "text/plain":
            continue
        if part.get_content_disposition() == "attachment" or part.get_filename():
            continue
        body = _decode_text_part(part)
        if body.strip():
            return clean_body(body)
    return ""


def extract_attachments(message):
    attachments = []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        if part.get_content_disposition() != "attachment" and not filename:
            continue

        payload = part.get_payload(decode=True) or b""
        attachments.append(
            {
                "filename": filename or f"attachment_{len(attachments) + 1}",
                "content_type": part.get_content_type() or "",
                "size": len(payload),
            }
        )
    return attachments


def parse_email_message(message):
    return {
        "from": str(message.get("From", "")),
        "to": str(message.get("To", "")),
        "cc": str(message.get("Cc", "")),
        "bcc": str(message.get("Bcc", "")),
        "date": message.get("Date"),
        "subject": str(message.get("Subject", "")),
        "message_id": str(message.get("Message-ID", "")),
        "in_reply_to": str(message.get("In-Reply-To", "")),
        "body": extract_body(message),
        "attachments": extract_attachments(message),
    }


def parse_email_file(file_path):
    with Path(file_path).open("rb") as source:
        message = BytesParser(policy=policy.default).parse(source)
    return parse_email_message(message)
