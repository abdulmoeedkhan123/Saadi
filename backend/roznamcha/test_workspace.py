from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse


class RoznamchaWorkspaceViewTests(TestCase):
    def test_workspace_requires_authentication(self):
        response = self.client.get(reverse("roznamcha-workspace"))
        self.assertEqual(response.status_code, 401)

    def test_manager_can_open_workspace(self):
        manager = get_user_model().objects.create_user(
            username="workspace-manager", password="test"
        )
        group, _ = Group.objects.get_or_create(name="Manager")
        manager.groups.add(group)
        self.client.force_login(manager)
        response = self.client.get(reverse("roznamcha-workspace"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Daily register")
        self.assertContains(response, "اردو")
