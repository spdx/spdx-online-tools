# SPDX-FileCopyrightText: 2017 Rohit Lodha
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Tests for Submit License API.
"""

from types import SimpleNamespace
from unittest import skipIf
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied
from django.urls import reverse
from django.utils.timezone import now, timedelta
from oauth2_provider.models import AccessToken, Application
from oauth2_provider.settings import oauth2_settings
from oauthlib.common import generate_token
from requests import get
from rest_framework.test import APIClient, APITestCase

from api.models import SubmitLicenseModel
from api.oauth import generate_github_access_token, get_user_from_token
from api.views import generateLicenseXml
from config.secret import getAuthCode, getGithubKey, getGithubSecret


class SubmitLicenseModelsTests(APITestCase):

    def setUp(self):
        self.username = "submitlicenseapitestuser"
        self.password = "submitlicenseapitestpass"
        self.tearDown()
        self.credentials = {"username": self.username, "password": self.password}
        u = User.objects.create_user(**self.credentials)
        u.is_staff = True
        u.save()
        app = Application(
            client_type="confidential",
            authorization_grant_type="password",
            name="Owner",
            user=u,
        )
        app.save()
        self.user = u
        self.emptyCode = ""
        self.invalidCode = "code123"
        self.fullname = "BSD Zero Clause License"
        self.shortIdentifier = "0BSD"
        self.sourceUrl = "http://landley.net/toybox/license.html"
        self.urls = [self.sourceUrl]
        self.incorrectOsiApproved = "no"  # "no" is not a valid choice for osi
        self.osiApproved = "Rejected"
        self.comments = ""
        self.notes = ""
        self.licenseHeader = ""
        self.text = '<text> <copyrightText> <p>Copyright (C) 2006 by Rob Landley &lt;rob@landley.net&gt;</p> </copyrightText> <p>Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted.</p> <p>THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.</p> </text>'
        self.userEmail = "test@mail.com"
        self.licenseAuthorName = ""
        self.listVersionAdded = ""
        self.xml = '<SPDXLicenseCollection xmlns="http://www.spdx.org/license"><license isOsiApproved="false" licenseId="0BSD" listVersionAdded="" name="BSD Zero Clause License"><crossRefs><crossRef>http://landley.net/toybox/license.html</crossRef></crossRefs><standardLicenseHeader /><notes /><text><p>&lt;text&gt; &lt;copyrightText&gt; &lt;p&gt;Copyright (C) 2006 by Rob Landley &amp;lt;rob@landley.net&amp;gt;&lt;/p&gt; &lt;/copyrightText&gt; &lt;p&gt;Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted.&lt;/p&gt; &lt;p&gt;THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.&lt;/p&gt; &lt;/text&gt;</p></text></license></SPDXLicenseCollection>'
        self.data = {
            "fullname": self.fullname,
            "shortIdentifier": self.shortIdentifier,
            "sourceUrl": self.sourceUrl,
            "osiApproved": self.osiApproved,
            "notes": self.notes,
            "licenseHeader": self.licenseHeader,
            "text": self.text,
            "userEmail": self.userEmail,
            "licenseAuthorName": self.licenseAuthorName,
            "urlType": "tests",
        }

    def tearDown(self):
        try:
            u = User.objects.get_by_natural_key(self.username)
            u.delete()
        except ObjectDoesNotExist:
            pass
        SubmitLicenseModel.objects.all().delete()

    def test_submitlicense_api(self):
        # GET and POST need a login
        for request in (self.client.get, self.client.post):
            with self.subTest(request.__name__):
                resp1 = request(reverse("submit_license-api"), secure=True)
                self.assertEqual(resp1.status_code, 401)
        # Access get after login
        app = Application.objects.get(name="Owner")
        token = generate_token()
        expires = now() + timedelta(seconds=oauth2_settings.ACCESS_TOKEN_EXPIRE_SECONDS)
        scope = "read write"
        access_token = AccessToken.objects.create(
            user=self.user, application=app, expires=expires, token=token, scope=scope
        )
        access_token.save()
        self.auth = "Bearer {0}".format(access_token.token)
        resp2 = self.client.get(
            reverse("submit_license-api"), HTTP_AUTHORIZATION=self.auth
        )
        self.assertEqual(resp2.status_code, 200)

    def test_generate_xml(self):
        # View for generating an XML from license submittal form fields
        xml = generateLicenseXml(
            self.osiApproved,
            self.shortIdentifier,
            self.fullname,
            self.listVersionAdded,
            self.urls,
            self.licenseHeader,
            self.notes,
            self.text,
        )
        self.assertEqual(self.xml, xml)

    def test_submitlicense_api_with_invalid_code(self):
        self.client.login(username=self.username, password=self.password)
        # Post submit license API with empty authentication code
        resp3 = self.client.post(
            reverse("submit_license-api"),
            {
                "code": self.emptyCode,
                "fullname": self.fullname,
                "shortIdentifier": self.shortIdentifier,
                "licenseAuthorName": self.licenseAuthorName,
                "userEmail": self.userEmail,
                "text": self.text,
                "osiApproved": self.osiApproved,
                "sourceUrl": self.sourceUrl,
            },
            format="multipart",
        )
        self.assertIn("No authentication code provided.", str(resp3.content))
        # Post submit license API with invalid authentication code
        resp4 = self.client.post(
            reverse("submit_license-api"),
            {
                "code": self.invalidCode,
                "fullname": self.fullname,
                "shortIdentifier": self.shortIdentifier,
                "licenseAuthorName": self.licenseAuthorName,
                "userEmail": self.userEmail,
                "text": self.text,
                "osiApproved": self.osiApproved,
                "sourceUrl": self.sourceUrl,
            },
            format="multipart",
        )
        self.assertIn("Authentication code provided is incorrect.", str(resp4.content))

    @skipIf(
        not getAuthCode(),
        "You need to set the authentication code in the secret.py file for this test to be executed properly.",
    )
    def test_submitlicense_api_with_valid_fields(self):
        # Test working of oauth.py file
        app = Application.objects.get(name="Owner")
        auth_code = getAuthCode()
        github_client_id = getGithubKey()
        github_client_secret = getGithubSecret()
        try:
            github_access_token = generate_github_access_token(
                github_client_id, github_client_secret, auth_code
            )
        except PermissionDenied:
            self.fail(
                "Couldn't generate github access_token check if the code is correct. NOTE: You can only used your code once."
            )
        resp5 = self.client.post(
            "/auth/convert-token",
            {
                "grant_type": "convert_token",
                "token": github_access_token,
                "backend": "github",
                "client_id": app.client_id,
                "client_secret": app.client_secret,
            },
        )
        self.assertIn(
            "access_token", resp5.data, "Couldn't generate django access_token"
        )
        access_token = resp5.data["access_token"]  # django access token
        user = get_user_from_token(access_token)
        userID = user.id
        resp6 = get(
            "https://api.github.com/user",
            headers={"Authorization": "token %s" % github_access_token},
        )
        self.assertIn(user.username, resp6.json()["login"])
        # Test submit licence with valid auth code and valid fields
        self.data.update(
            {"user_id": userID, "code": auth_code, "token": github_access_token}
        )
        resp7 = self.client.post(
            reverse("submit_license-api"), self.data, format="multipart"
        )
        self.assertEqual(resp7.status_code, 201)
        self.assertEqual(
            resp7.data["result"],
            "Success! The license request has been successfully submitted.",
        )
        self.assertEqual(resp7.data["owner"], userID)

    @patch("api.views.createIssue", return_value=(201, 1, "https://example.com/1"))
    @patch("social_core.backends.github.GithubOAuth2.get_json")
    @patch("api.oauth.requests.post")
    def test_submitlicense_api_token_exchange(
        self, mock_post, mock_get_json, mock_create_issue
    ):
        """The GitHub token goes through the real /auth/convert-token/ endpoint"""
        github_token = "gho_Abc_123"
        app = Application.objects.create(
            client_type="confidential",
            authorization_grant_type="password",
            client_secret="test-secret",
            name="Token exchange",
            user=self.user,
        )
        github_calls = []

        def fake_get_json(url, *_, **kwargs):
            github_calls.append((url, str(kwargs)))
            if url.endswith("/token"):  # newer social-auth-core checks the token's app
                return {"app": {"client_id": "github-key"}}
            if url.endswith("/emails"):
                return []
            return {"id": 1, "login": "octo", "email": "", "name": ""}

        mock_get_json.side_effect = fake_get_json
        server = APIClient()

        def fake_post(url, params=None, data=None, **_):
            if url.startswith("https://github.com/"):
                body = f"access_token={github_token}&scope=&token_type=bearer"
                return SimpleNamespace(content=body.encode())
            path = urlsplit(url).path
            if params:
                path += "?" + urlencode(params)
            return server.post(path, data or {}, secure=True)

        mock_post.side_effect = fake_post
        self.client.login(username=self.username, password=self.password)
        self.data.update({"code": "code123"})
        with self.settings(
            OAUTHTOOLKIT_APP_CLIENT_ID=app.client_id,
            OAUTHTOOLKIT_APP_CLIENT_SECRET="test-secret",
            SOCIAL_AUTH_GITHUB_KEY="github-key",
            SOCIAL_AUTH_GITHUB_SECRET="github-secret",
        ):
            resp = self.client.post(
                reverse("submit_license-api"),
                self.data,
                format="multipart",
                secure=True,
            )
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(github_calls)
        for url, request_args in github_calls:
            self.assertIn(github_token, request_args, url)
        self.assertIn(github_token, mock_create_issue.call_args.args)
        owner = User.objects.get(id=resp.data["owner"])
        self.assertEqual(owner.social_auth.get(provider="github").uid, "1")

    def test_submitlicense_api_with_invalid_fields(self):
        self.client.login(username=self.username, password=self.password)
        # Test for invalid serializer
        resp8 = self.client.post(reverse("submit_license-api"), {}, format="multipart")
        self.assertEqual(resp8.status_code, 400)
        # Test with incorrect osi choice
        resp9 = self.client.post(
            reverse("submit_license-api"),
            {"osiApproved": self.incorrectOsiApproved},
            format="multipart",
        )
        self.assertEqual(resp9.status_code, 400)
        self.assertIn("is not a valid choice.", str(resp9.content))
