from datetime import timedelta
from email.message import EmailMessage
from io import StringIO
from pathlib import Path
import tempfile

from django.core.management import call_command
from django.contrib.postgres.search import SearchVector
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .management.commands.import_enron import Command as ImportEnronCommand
from .models import Email, Employee, Folder


class EnronViewsTestCase(TestCase):
    @staticmethod
    def _ctx(response, key, default=None):
        # Standard Django test response context
        if response.context is not None:
            try:
                return response.context[key]
            except (KeyError, TypeError):
                pass

            # ContextList fallback
            try:
                for layer in response.context:
                    if hasattr(layer, "get") and key in layer:
                        return layer[key]
            except TypeError:
                pass

        # TemplateResponse fallback
        context_data = getattr(response, "context_data", None)
        if isinstance(context_data, dict) and key in context_data:
            return context_data[key]

        return default

    def _emails_from_response(self, response):
        emails = self._ctx(response, "emails")
        if emails is not None:
            return emails

        page_obj = self._ctx(response, "page_obj")
        if page_obj is not None:
            return page_obj.object_list

        object_list = self._ctx(response, "object_list")
        if object_list is not None:
            return object_list

        self.fail("No email collection found in response context")

    @classmethod
    def setUpTestData(cls):
        cls.folder = Folder.objects.create(name="inbox")

        cls.alice = Employee.objects.create(name="Alice", email="alice@enron.com")
        cls.bob = Employee.objects.create(name="Bob", email="bob@enron.com")
        cls.charlie = Employee.objects.create(name="Charlie", email="charlie@enron.com")

        now = timezone.now()

        # Root email for thread
        cls.root_email = Email.objects.create(
            message_id="<msg-root@enron>",
            date=now - timedelta(days=3),
            subject="Energy strategy Q1",
            body="Discussion about market strategy and energy contracts.",
            from_employee=cls.alice,
            folder=cls.folder,
        )
        cls.root_email.to_employees.add(cls.bob)

        # Reply 1
        cls.reply_1 = Email.objects.create(
            message_id="<msg-reply-1@enron>",
            date=now - timedelta(days=2),
            subject="Re: Energy strategy Q1",
            body="I agree with the proposed market strategy.",
            from_employee=cls.bob,
            folder=cls.folder,
            in_reply_to=cls.root_email,
        )
        cls.reply_1.to_employees.add(cls.alice)

        # Reply 2 (child of reply_1)
        cls.reply_2 = Email.objects.create(
            message_id="<msg-reply-2@enron>",
            date=now - timedelta(days=1),
            subject="Re: Energy strategy Q1 - follow-up",
            body="Adding legal review and compliance checks.",
            from_employee=cls.charlie,
            folder=cls.folder,
            in_reply_to=cls.reply_1,
        )
        cls.reply_2.to_employees.add(cls.alice, cls.bob)

        # Unrelated email
        cls.other_email = Email.objects.create(
            message_id="<msg-other@enron>",
            date=now,
            subject="Cafeteria menu",
            body="Lunch options for next week.",
            from_employee=cls.charlie,
            folder=cls.folder,
        )
        cls.other_email.to_employees.add(cls.alice)

        # Populate search_vector for FTS tests
        Email.objects.all().update(search_vector=SearchVector("subject", "body"))

    def test_home_page(self):
        response = self.client.get(reverse("enron:home"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("total_emails", response.context)
        self.assertIn("total_employees", response.context)
        self.assertEqual(response.context["total_emails"], 4)

    def test_dashboard_page(self):
        response = self.client.get(reverse("enron:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("chart_labels", response.context)
        self.assertIn("chart_values", response.context)
        self.assertIn("top_senders", response.context)

    def test_search_by_keyword_fts(self):
        response = self.client.get(reverse("enron:search_emails"), {"q": "strategy"})
        self.assertEqual(response.status_code, 200)

        emails = self._emails_from_response(response)
        ids = {e.id for e in emails}

        self.assertIn(self.root_email.id, ids)
        self.assertIn(self.reply_1.id, ids)
        self.assertIn(self.reply_2.id, ids)
        self.assertNotIn(self.other_email.id, ids)

    def test_search_by_sender(self):
        response = self.client.get(
            reverse("enron:search_emails"),
            {"sender": "charlie@enron.com"},
        )
        self.assertEqual(response.status_code, 200)

        emails = self._emails_from_response(response)
        ids = {e.id for e in emails}

        self.assertIn(self.reply_2.id, ids)
        self.assertIn(self.other_email.id, ids)
        self.assertNotIn(self.root_email.id, ids)

    def test_search_without_filters_returns_paginated_results(self):
        response = self.client.get(reverse("enron:search_emails"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(str(self._ctx(response, "total_results")), "4")
        self.assertTrue(bool(self._ctx(response, "search_hint")))
        self.assertTrue(bool(self._ctx(response, "enable_pagination")))
        self.assertEqual(self._ctx(response, "current_page"), 1)

        emails = self._emails_from_response(response)
        ids = {e.id for e in emails}
        self.assertIn(self.root_email.id, ids)
        self.assertIn(self.reply_1.id, ids)
        self.assertIn(self.reply_2.id, ids)
        self.assertIn(self.other_email.id, ids)

    def test_search_by_date_range(self):
        date_from = (timezone.now() - timedelta(days=2)).date().isoformat()
        response = self.client.get(
            reverse("enron:search_emails"),
            {"date_from": date_from},
        )
        self.assertEqual(response.status_code, 200)

        emails = self._emails_from_response(response)
        ids = {e.id for e in emails}

        self.assertIn(self.reply_1.id, ids)
        self.assertIn(self.reply_2.id, ids)
        self.assertIn(self.other_email.id, ids)
        self.assertNotIn(self.root_email.id, ids)

    def test_thread_detail_builds_full_conversation(self):
        response = self.client.get(
            reverse("enron:thread_detail", args=[self.reply_2.id])
        )
        self.assertEqual(response.status_code, 200)

        self.assertEqual(response.context["root"].id, self.root_email.id)
        conversation_ids = [e.id for e in response.context["conversation"]]
        self.assertEqual(
            conversation_ids,
            [self.root_email.id, self.reply_1.id, self.reply_2.id],
        )

    def test_influence_graph(self):
        response = self.client.get(reverse("enron:influence_graph"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("connections", response.context)

        connections = list(response.context["connections"])
        # Verify at least one expected edge exists
        has_alice_to_bob = any(
            c["from_employee__email"] == "alice@enron.com"
            and c["to_employees__email"] == "bob@enron.com"
            for c in connections
        )
        self.assertTrue(has_alice_to_bob)

    def test_email_list_page(self):
        response = self.client.get(reverse("enron:email_list"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("emails", response.context)
        self.assertIn("stats", response.context)
        self.assertEqual(response.context["stats"]["total_emails"], 4)

    def test_import_command_resolves_parent_imported_later(self):
        parent = Email.objects.create(
            message_id="<late-parent@enron>",
            subject="Parent",
            from_employee=self.alice,
        )
        child = Email.objects.create(
            message_id="<early-child@enron>",
            subject="Reply",
            from_employee=self.bob,
        )

        linked, unresolved = ImportEnronCommand().resolve_pending_replies(
            {child.message_id: parent.message_id}
        )

        child.refresh_from_db()
        self.assertEqual((linked, unresolved), (1, 0))
        self.assertEqual(child.in_reply_to_id, parent.id)

    def test_import_command_reports_missing_thread_parent(self):
        child = Email.objects.create(
            message_id="<orphan-reply@enron>",
            subject="Reply",
            from_employee=self.bob,
        )

        linked, unresolved = ImportEnronCommand().resolve_pending_replies(
            {child.message_id: "<missing-parent@enron>"}
        )

        child.refresh_from_db()
        self.assertEqual((linked, unresolved), (0, 1))
        self.assertIsNone(child.in_reply_to_id)

    def test_import_command_parses_mime_and_links_later_parent(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            corpus = Path(temporary_directory)
            child_message = EmailMessage()
            child_message["From"] = "bob@enron.com"
            child_message["To"] = "alice@enron.com"
            child_message["Date"] = "Tue, 02 Jan 2001 12:00:00 +0000"
            child_message["Message-ID"] = "<child@enron>"
            child_message["In-Reply-To"] = "<parent@enron>"
            child_message["Subject"] = "Re: project"
            child_message.set_content("Réponse.")
            (corpus / "a-child.eml").write_bytes(child_message.as_bytes())

            parent_message = EmailMessage()
            parent_message["From"] = "alice@enron.com"
            parent_message["To"] = "bob@enron.com"
            parent_message["Date"] = "Mon, 01 Jan 2001 12:00:00 +0000"
            parent_message["Message-ID"] = "<parent@enron>"
            parent_message["Subject"] = "Project"
            parent_message.set_content("Message initial.")
            parent_message.add_attachment(
                b"notes",
                maintype="text",
                subtype="plain",
                filename="notes.txt",
            )
            (corpus / "z-parent.eml").write_bytes(parent_message.as_bytes())

            output = StringIO()
            call_command(
                "import_enron",
                path=str(corpus),
                stdout=output,
                stderr=StringIO(),
            )

        parent = Email.objects.get(message_id="<parent@enron>")
        child = Email.objects.get(message_id="<child@enron>")
        self.assertEqual(child.in_reply_to_id, parent.id)
        self.assertEqual(parent.attachments.get().filename, "notes.txt")
        self.assertIsNotNone(parent.search_vector)
        self.assertIn("importes=2", output.getvalue())
        self.assertIn("threads_lies=1", output.getvalue())
        self.assertIn("erreurs=0", output.getvalue())