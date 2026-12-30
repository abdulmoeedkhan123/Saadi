from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse


class RoznamchaWorkspaceViewTests(TestCase):
    def test_workspace_requires_authentication(self):
        response = self.client.get(reverse("roznamcha-workspace"))
        self.assertEqual(response.status_code, 401)

    def test_workspace_sets_csrf_cookie_for_browser_posts(self):
        manager = get_user_model().objects.create_user(
            username="workspace-csrf-manager", password="test"
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        manager.groups.add(group)
        client = Client(enforce_csrf_checks=True)
        client.force_login(manager)
        response = client.get(reverse("roznamcha-workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrftoken", response.cookies)

    def test_manager_can_open_workspace(self):
        manager = get_user_model().objects.create_user(
            username="workspace-manager", password="test"
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        manager.groups.add(group)
        self.client.force_login(manager)
        response = self.client.get(reverse("roznamcha-workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Simple working registers")
        self.assertContains(response, "اردو")

    def test_workspace_exposes_three_simple_register_sections(self):
        manager = get_user_model().objects.create_user(
            username="workspace-entry-manager", password="test"
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        manager.groups.add(group)
        self.client.force_login(manager)
        response = self.client.get(reverse("roznamcha-workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Roznamcha OCR register")
        self.assertContains(response, "Stock register")
        self.assertContains(response, "Staff debit-credit register")
        self.assertContains(response, 'id="scan-upload"')
        self.assertContains(response, 'id="stock-purchase-form"')
        self.assertContains(response, 'id="staff-ledger-form"')
