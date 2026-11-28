import os
import re
from datetime import datetime
from email.utils import parsedate_to_datetime, getaddresses

from django.core.management.base import BaseCommand, CommandError
from django.contrib.postgres.search import SearchVector
from django.db import DatabaseError

from polls.models import Employee, Email, Folder, Attachment
from scripts.email_parser import parse_email_file


class Command(BaseCommand):
    help = "Import des emails du corpus Enron (mode incremental/idempotent)"
    MIN_VALID_YEAR = 1990
    MAX_VALID_YEAR = 2010

    def add_arguments(self, parser):
        parser.add_argument(
            "--path",
            type=str,
            required=True,
            help="Chemin vers le dossier maildir (racine du corpus Enron)",
        )

    def get_or_create_employee(self, addr):
        if not addr:
            return None
        addr = addr.lower().strip()
        employee, _ = Employee.objects.get_or_create(
            email=addr,
            defaults={"name": addr.split("@")[0]},
        )
        return employee

    def parse_addresses(self, header):
        if not header:
            return []
        addresses = getaddresses([header])
        return [addr.lower().strip() for _name, addr in addresses if addr]

    @staticmethod
    def normalize_message_id(value):
        if not value:
            return ""
        match = re.search(r"<[^>]+>", str(value))
        return match.group(0) if match else str(value).strip()

    def resolve_pending_replies(self, pending_replies, batch_size=500):
        linked = 0
        unresolved = 0
        reply_items = list(pending_replies.items())

        for offset in range(0, len(reply_items), batch_size):
            batch = reply_items[offset : offset + batch_size]
            child_ids = [message_id for message_id, _ in batch]
            parent_ids = [parent_id for _, parent_id in batch]
            children = Email.objects.filter(
                message_id__in=child_ids, in_reply_to__isnull=True
            ).in_bulk(field_name="message_id")
            parents = Email.objects.filter(message_id__in=parent_ids).in_bulk(
                field_name="message_id"
            )

            changed = []
            for child_id, parent_id in batch:
                child = children.get(child_id)
                parent = parents.get(parent_id)
                if child is None or child_id == parent_id:
                    continue
                if parent is None:
                    unresolved += 1
                    continue
                child.in_reply_to_id = parent.id
                changed.append(child)

            if changed:
                Email.objects.bulk_update(changed, ["in_reply_to"])
                linked += len(changed)

        return linked, unresolved

    @staticmethod
    def store_attachments(email_obj, attachments):
        for attachment in attachments:
            Attachment.objects.get_or_create(
                email=email_obj,
                filename=attachment["filename"],
                content_type=attachment["content_type"],
                size=attachment["size"],
            )

    def parse_email_date(self, date_str):
        if not date_str:
            return None
        try:
            date = (
                date_str
                if isinstance(date_str, datetime)
                else parsedate_to_datetime(str(date_str))
            )
        except (OverflowError, TypeError, ValueError):
            return None

        # Some malformed 2-digit years can be interpreted in the future (e.g. 2044).
        if not date or date.year < self.MIN_VALID_YEAR or date.year > self.MAX_VALID_YEAR:
            return None
        return date

    def handle(self, *args, **options):
        root_path = options["path"]

        if not os.path.isdir(root_path):
            raise CommandError(f"Chemin invalide: {root_path}")

        self.stdout.write(f"Debut import: {root_path}")

        total_files = 0
        for _root, _dirs, files in os.walk(root_path):
            total_files += len(files)
        self.stdout.write(f"Fichiers detectes: {total_files}")

        # Set des message_id deja en base -> reprise rapide sans reimport
        existing_ids = dict(Email.objects.values_list("message_id", "id"))
        self.stdout.write(f"Message-ID deja en base: {len(existing_ids)}")

        processed = 0
        imported = 0
        already_exists = 0
        skipped = 0
        errors = 0
        fts_skipped = 0
        invalid_dates = 0
        pending_replies = {}

        unknown_sender, _ = Employee.objects.get_or_create(
            email="unknown@enron.local",
            defaults={"name": "Unknown Sender"},
        )

        for root, _dirs, files in os.walk(root_path):
            folder_name = os.path.basename(root) or "root"
            folder, _ = Folder.objects.get_or_create(name=folder_name)

            for filename in files:
                processed += 1
                filepath = os.path.join(root, filename)

                try:
                    parsed = parse_email_file(filepath)
                    message_id = parsed["message_id"] or filename
                    subject = parsed["subject"]
                    date_str = parsed["date"]
                    parent_message_id = self.normalize_message_id(
                        parsed["in_reply_to"]
                    )
                    if parent_message_id:
                        pending_replies[message_id] = parent_message_id

                    # Skip rapide si deja importe
                    if message_id in existing_ids:
                        already_exists += 1
                        if parsed["attachments"]:
                            email_obj = Email.objects.only("id").get(
                                pk=existing_ids[message_id]
                            )
                            self.store_attachments(email_obj, parsed["attachments"])
                        if processed % 10000 == 0:
                            self.stdout.write(
                                f"Progression: {processed}/{total_files} | "
                                f"importes={imported} deja={already_exists} "
                                f"ignores={skipped} erreurs={errors}"
                            )
                        continue

                    date = self.parse_email_date(date_str)
                    if date_str and date is None:
                        invalid_dates += 1

                    to_addrs = self.parse_addresses(parsed["to"])
                    cc_addrs = self.parse_addresses(parsed["cc"])
                    bcc_addrs = self.parse_addresses(parsed["bcc"])
                    body = parsed["body"]

                    sender_email = self.parse_addresses(parsed["from"])
                    sender = self.get_or_create_employee(sender_email[0]) if sender_email else unknown_sender
                    if not sender:
                        skipped += 1
                        continue

                    email_obj = Email.objects.create(
                        message_id=message_id,
                        subject=subject,
                        body=body,  # body complet conserve
                        date=date,
                        from_employee=sender,
                        folder=folder,
                    )
                    imported += 1
                    existing_ids[message_id] = email_obj.id

                    # Destinataires
                    for addr in to_addrs:
                        emp = self.get_or_create_employee(addr)
                        if emp:
                            email_obj.to_employees.add(emp)

                    for addr in cc_addrs:
                        emp = self.get_or_create_employee(addr)
                        if emp:
                            email_obj.cc_employees.add(emp)

                    for addr in bcc_addrs:
                        emp = self.get_or_create_employee(addr)
                        if emp:
                            email_obj.bcc_employees.add(emp)

                    self.store_attachments(email_obj, parsed["attachments"])

                    # FTS: on essaye, sinon on garde l'email sans index FTS
                    try:
                        Email.objects.filter(id=email_obj.id).update(
                            search_vector=SearchVector("subject", "body")
                        )
                    except DatabaseError as error:
                        fts_skipped += 1
                        self.stderr.write(
                            f"FTS non indexé pour {message_id} ({filepath}): {error}"
                        )

                except Exception as e:
                    errors += 1
                    self.stdout.write(f"Erreur: {filepath} -> {e}")

                if processed % 10000 == 0:
                    self.stdout.write(
                        f"Progression: {processed}/{total_files} | "
                        f"importes={imported} deja={already_exists} "
                        f"ignores={skipped} erreurs={errors}"
                    )

        self.stdout.write("Résolution différée des relations de réponse...")
        linked, unresolved = self.resolve_pending_replies(pending_replies)
        missing_search_vectors = Email.objects.filter(
            search_vector__isnull=True
        ).count()
        if missing_search_vectors:
            Email.objects.filter(search_vector__isnull=True).update(
                search_vector=SearchVector("subject", "body")
            )
            missing_search_vectors = Email.objects.filter(
                search_vector__isnull=True
            ).count()
        self.stdout.write(
            f"Resume: traites={processed}, importes={imported}, deja={already_exists}, "
            f"ignores={skipped}, erreurs={errors}, fts_non_indexes={fts_skipped}, "
            f"dates_invalides={invalid_dates}, "
            f"reponses_candidates={len(pending_replies)}, threads_lies={linked}, "
            f"parents_introuvables={unresolved}, "
            f"search_vector_vide={missing_search_vectors}, "
            f"emails_en_base={Email.objects.count()}, "
            f"employes_en_base={Employee.objects.count()}, "
            f"pieces_jointes_en_base={Attachment.objects.count()}"
        )
        self.stdout.write("Import termine")