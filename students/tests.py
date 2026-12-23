import base64
import ssl
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from student_ai.settings import _mysql_ssl_context

from .ai_helper import AIServiceError, ask_openai
from .models import Student


class OpenAIIntegrationTests(SimpleTestCase):
    @override_settings(
        OPENAI_API_KEY="test-key",
        OPENAI_MODEL="test-model",
        OPENAI_TIMEOUT=17,
    )
    @patch("students.ai_helper.requests.post")
    def test_sends_json_mode_chat_completion_request(self, post):
        response = post.return_value
        response.status_code = 200
        response.json.return_value = {
            "choices": [{"message": {"content": '{"name": "Maya"}'}}]
        }

        result = ask_openai("Find Maya")

        self.assertEqual(result, {"name": "Maya"})
        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.openai.com/v1/chat/completions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(kwargs["json"]["model"], "test-model")
        self.assertEqual(kwargs["json"]["messages"][1]["content"], "Find Maya")
        self.assertEqual(kwargs["json"]["response_format"], {"type": "json_object"})
        self.assertEqual(kwargs["timeout"], 17)

    @override_settings(OPENAI_API_KEY="")
    @patch("students.ai_helper.requests.post")
    def test_missing_api_key_uses_local_parser(self, post):
        result = ask_openai("Find Maya")

        self.assertEqual(result["name"], "maya")
        post.assert_not_called()

    @override_settings(OPENAI_API_KEY="")
    def test_local_parser_handles_marks_query(self):
        result = ask_openai("above 50 students")

        self.assertEqual(result["marks_gt"], 50)

    @override_settings(OPENAI_API_KEY="")
    def test_local_parser_handles_attendance_below_query(self):
        result = ask_openai("attendance below 75")

        self.assertEqual(result["attendance_lt"], 75)

    @override_settings(
        OPENAI_API_KEY="test-key",
        OPENAI_MODEL="test-model",
        OPENAI_TIMEOUT=17,
    )
    @patch("students.ai_helper.requests.post")
    def test_rejected_key_uses_local_parser(self, post):
        post.return_value.status_code = 401

        result = ask_openai("above 50 students")

        self.assertEqual(result["marks_gt"], 50)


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

    @patch("students.views.ai_helper.ask_openai")
    def test_sidebar_reopens_a_previous_search(self, ask_openai):
        ask_openai.side_effect = [{"name": "Maya"}, {"name": "Jordan"}]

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
