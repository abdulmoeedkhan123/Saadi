from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse


class OperationsDashboardTests(TestCase):
    def test_dashboard_requires_authentication(self):
        response = self.client.get(reverse("operations-dashboard"))
        self.assertEqual(response.status_code, 401)

    def test_authenticated_user_can_open_dashboard_and_get_csrf_cookie(self):
        user = get_user_model().objects.create_user(
            username="operations-user",
            password="test-password",
        )
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        response = client.get(reverse("operations-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", response.cookies)
        self.assertContains(response, "Farm operations")
        self.assertContains(response, "Agriculture")
        self.assertContains(response, "Silage")
        self.assertContains(response, "Livestock")
        self.assertContains(response, "Inventory")
        self.assertContains(response, "Machinery and meat")

    def test_dashboard_links_existing_operational_workflows(self):
        user = get_user_model().objects.create_user(
            username="operations-workflows-user",
            password="test-password",
        )
        self.client.force_login(user)
        response = self.client.get(reverse("operations-dashboard"))
        for module_id in (
            'id="agriculture"',
            'id="silage"',
            'id="livestock"',
            'id="inventory"',
            'id="workforce"',
            'id="assets"',
            'id="weight-form"',
            'id="attendance-form"',
        ):
            self.assertContains(response, module_id)
        self.assertContains(response, "core/operations.js")
