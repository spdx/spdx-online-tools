# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Tests that every page that stores uploaded files stores them in MEDIA_ROOT.
"""

import os
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from app.core import user_upload_folder

CONVERT = {
    "cfilename": "out",
    "cfileformat": ".json",
    "from_format": "TAG",
    "to_format": "JSON",
}


class UserUploadFolderTestCase(SimpleTestCase):
    """Tests for app.core.user_upload_folder"""

    def test_folder_is_under_the_username(self):
        """Characters that Django allows in a username are kept"""
        for username in ("alice", "a.b", "..a", "bob@example.com", "AnonymousUser"):
            with self.subTest(username=username):
                folder, _, name = user_upload_folder(username).partition("/")
                self.assertEqual(folder, username)
                self.assertTrue(name.isdigit())

    def test_relative_paths_are_rejected(self):
        """A username that is a path, or empty, is rejected"""
        for username in ("", ".", "..", "../a", "a/b", "a\\b"):
            with self.subTest(username=username):
                with self.assertRaises(ValueError):
                    user_upload_folder(username)


class UploadPagesTestCase(TestCase):
    """Uploads from an existing account with the name "..", on each page."""

    def test_nothing_is_stored(self):
        """The upload fails and no file is stored, inside or outside MEDIA_ROOT"""
        self.client.force_login(User.objects.create_user(".."))
        pages = (
            ("validate", {"format": "TAG"}, "file"),
            ("ntia_checker", {"format": "TAG"}, "file"),
            ("convert", CONVERT, "file"),
            ("compare", {"rfilename": "out"}, "files"),
            ("xml-upload", {"uploadButton": "uploadButton", "page_id": "x"}, "file"),
            ("validate-xml", {"xmlText": "<a/>"}, None),
        )
        for page, data, field in pages:
            for headers in ({}, {"x-requested-with": "XMLHttpRequest"}):
                with (
                    self.subTest(page=page, headers=headers),
                    tempfile.TemporaryDirectory() as root,
                ):
                    media = os.path.join(root, "media")
                    os.makedirs(media)
                    files = [SimpleUploadedFile(f"{i}.xml", b"<a/>") for i in range(2)]
                    payload = dict(data)
                    if field:
                        payload[field] = files if field == "files" else files[0]
                    with self.settings(MEDIA_ROOT=media):
                        resp = self.client.post(
                            reverse(page), payload, secure=True, headers=headers
                        )
                    self.assertGreaterEqual(resp.status_code, 400)
                    self.assertEqual(os.listdir(root), ["media"])
                    self.assertEqual(os.listdir(media), [])
