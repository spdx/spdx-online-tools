# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Tests for signing in with GitHub, with the replies from GitHub mocked.

They exercise the installed social-auth packages with this project's settings,
so that an upgrade that breaks the sign-in fails here.
"""

import re
from unittest import skipIf
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from social_core.backends.github import GithubOAuth2
from social_core.exceptions import AuthException

from app.models import LicenseRequest, UserID
from tests.test_helpers import SELENIUM_AVAILABLE, BaseSeleniumTestCase

if SELENIUM_AVAILABLE:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait


def _github_reply(url, *_, **__):
    """Reply like GitHub to the requests made during the sign-in."""
    if url.startswith("https://github.com/login/oauth/access_token"):
        data = {
            "access_token": "gho_Abc_123",
            "scope": "public_repo",
            "token_type": "bearer",
        }
    elif url.endswith("/token"):  # newer versions check which app the token is for
        data = {"app": {"client_id": "github-key"}}
    elif url.endswith("/user/emails"):
        data = [{"email": "octo@example.com", "primary": True, "verified": True}]
    elif url.endswith("/user"):
        data = {"id": 1, "login": "octo", "name": "Octo Cat", "email": ""}
    else:
        raise AssertionError(f"Unexpected request: {url}")
    return Mock(status_code=200, json=lambda: data)


@override_settings(
    SOCIAL_AUTH_GITHUB_KEY="github-key", SOCIAL_AUTH_GITHUB_SECRET="github-secret"
)
class GitHubLoginTestCase(TestCase):
    """Signs in through /oauth/login/github/ and /oauth/complete/github/."""

    def _sign_in(self, state=None):
        start = self.client.post(
            reverse("social:begin", args=("github",)), {"next": "/app/"}, secure=True
        )
        self.assertEqual(start.status_code, 302)
        github = urlsplit(start["Location"])
        self.assertEqual(github.netloc, "github.com")
        sent = parse_qs(github.query)
        self.assertEqual(sent["client_id"], ["github-key"])
        with patch(
            "social_core.backends.base.BaseAuth.request", side_effect=_github_reply
        ):
            return self.client.get(
                reverse("social:complete", args=("github",)),
                {"code": "code123", "state": state or sent["state"][0]},
                secure=True,
            )

    def test_first_sign_in_creates_user(self):
        """The first sign-in creates a user with the GitHub details the app uses"""
        resp = self._sign_in()
        self.assertRedirects(resp, "/app/", fetch_redirect_response=False)
        user = User.objects.get(username="octo")
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.id)
        self.assertEqual(user.email, "octo@example.com")
        self.assertEqual((user.first_name, user.last_name), ("Octo", "Cat"))
        github = user.social_auth.get(provider="github")
        self.assertEqual(github.uid, "1")
        self.assertEqual(github.extra_data["access_token"], "gho_Abc_123")
        self.assertEqual(github.extra_data["login"], "octo")
        self.assertEqual(UserID.objects.get(user=user).organisation, "none")

    def test_second_sign_in_uses_same_user(self):
        """Signing in again does not create another user"""
        self._sign_in()
        self.client.logout()
        self._sign_in()
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(UserID.objects.count(), 1)
        self.assertIn("_auth_user_id", self.client.session)

    def test_wrong_state_is_rejected(self):
        """A reply that does not belong to this browser's sign-in is rejected"""
        try:  # some versions raise, others redirect
            self._sign_in(state="wrong")
        except AuthException:
            pass
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertFalse(User.objects.exists())

    def test_pages_start_sign_in_with_post(self):
        """Every page that offers the sign-in posts to it, with a CSRF token"""
        begin = reverse("social:begin", args=("github",))
        for page in ("login", "register", "submit-new-license"):
            with self.subTest(page=page):
                browser = Client(enforce_csrf_checks=True)
                html = browser.get(reverse(page), secure=True).content.decode()
                self.assertNotIn(f'href="{begin}', html)
                form = html[html.index(f'action="{begin}"') :]
                form = form[: form.index("</form>")]
                token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', form)
                resp = browser.post(
                    begin,
                    {"csrfmiddlewaretoken": token.group(1)},
                    secure=True,
                    HTTP_REFERER="https://testserver/",
                )
                self.assertEqual(resp.status_code, 302)


@skipIf(not SELENIUM_AVAILABLE, "Selenium not available (Firefox or Chrome required)")
@override_settings(
    SOCIAL_AUTH_GITHUB_KEY="github-key", SOCIAL_AUTH_GITHUB_SECRET="github-secret"
)
class GitHubLoginButtonTestCase(BaseSeleniumTestCase):
    """The login buttons that use JavaScript, in a browser. A page of this site
    takes the place of GitHub."""

    def _click_login(self, path, open_dialog=None):
        """Log in from this page, and return the address to come back to."""
        github = self.live_server_url + reverse("about")
        page = self.live_server_url + path
        wait = WebDriverWait(self.selenium, 10)
        with patch.object(GithubOAuth2, "AUTHORIZATION_URL", github):
            self.selenium.get(page)
            self.disable_animations()
            if open_dialog:
                wait.until(EC.element_to_be_clickable((By.ID, open_dialog))).click()
            wait.until(EC.element_to_be_clickable((By.ID, "github_auth_begin"))).click()
            wait.until(EC.url_contains(github))
        self.assertIn("client_id=github-key", self.selenium.current_url)
        self.client.cookies["sessionid"] = self.selenium.get_cookie("sessionid")[
            "value"
        ]
        return self.client.session["next"]

    def test_submission_page(self):
        path = reverse("submit-new-license")
        self.assertEqual(urlsplit(self._click_login(path)).path, path)

    def test_xml_editor(self):
        license_obj = LicenseRequest.objects.create(
            fullname="Test License", shortIdentifier="Test-1", xml="<license/>"
        )
        path = reverse("license_xml_editor", args=(license_obj.id,))
        self.assertEqual(
            urlsplit(self._click_login(path, "makePullRequest")).path, path
        )
