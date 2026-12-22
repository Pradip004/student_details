import base64
import ssl
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from student_ai.settings import _mysql_ssl_context

from .models import Student


class DatabaseSSLSettingsTests(SimpleTestCase):
    @patch("student_ai.settings.ssl.create_default_context")
    def test_custom_ca_is_used_without_hostname_check(self, create_context):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.verify_mode = ssl.CERT_REQUIRED
        context.verify_flags = ssl.VERIFY_X509_STRICT
        create_context.return_value = context
        ca_certificate = base64.b64encode(b"PEM certificate").decode("ascii")

        result = _mysql_ssl_context(ca_certificate)

        self.assertIs(result, context)
        create_context.assert_called_once_with(cadata="PEM certificate")
        self.assertFalse(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertFalse(context.verify_flags & ssl.VERIFY_X509_STRICT)


class AskAISearchHistoryTests(TestCase):
    def setUp(self):
        Student.objects.create(
            roll_number="P-1",
            full_name="Maya Patel",
            department="Design",
        )
        Student.objects.create(
            roll_number="P-2",
            full_name="Jordan Lee",
            department="Science",
        )

    @patch("students.views.ai_helper.ask_gemma")
    def test_sidebar_reopens_a_previous_search(self, ask_gemma):
        ask_gemma.side_effect = [{"name": "Maya"}, {"name": "Jordan"}]

        self.client.post(reverse("ask_ai"), {"question": "Find Maya"})
        first_search = self.client.session["search_history"][0]
        self.client.post(reverse("ask_ai"), {"question": "Find Jordan"})

        response = self.client.get(
            reverse("ai_results"),
            {"history": first_search["id"]},
        )

        self.assertContains(response, "Find Maya")
        self.assertContains(response, "Maya Patel")
        self.assertNotContains(response, "Jordan Lee")
        self.assertContains(response, "Recent searches")
