from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from .models import Student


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
