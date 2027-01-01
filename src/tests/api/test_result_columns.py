# SPDX-FileCopyrightText: 2026-present SPDX Contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""API results must fit in their database columns.

PostgreSQL rejects a value that is longer than its column. SQLite, which the
tests use by default, stores it without an error, so check the lengths here.
"""

import tempfile
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from api.models import CompareFileUpload, ConvertFileUpload, ValidateFileUpload
from tests.test_helpers import getExamplePath


class ResultColumnTests(APITestCase):
    """Use the longest user name, file name and output name that are allowed."""

    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.client.force_login(User.objects.create_user(username="u" * 150))

    def upload(self, example="SPDXTagExample-v2.2.spdx", length=100):
        extension = "." + example.rsplit(".", 1)[1]
        name = "f" * (length - len(extension)) + extension
        with open(getExamplePath(example), "rb") as f:
            return SimpleUploadedFile(name, f.read())

    def convert(self, **changes):
        data = {
            "file": self.upload(),
            "from_format": "TAG",
            "to_format": "RDFXML",
            "cfilename": "c" * 32,
        }
        return self.client.post(
            reverse("convert-api"), {**data, **changes}, format="multipart"
        )

    def assert_fits(self, model):
        record = model.objects.get()
        for field in model._meta.concrete_fields:  # pylint: disable=protected-access
            if field.max_length:
                length = len(str(getattr(record, field.attname) or ""))
                self.assertLessEqual(length, field.max_length, field.name)
        return record

    def test_validate(self):
        resp = self.client.post(
            reverse("validate-api"),
            {"file": self.upload(), "format": "TAG"},
            format="multipart",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assert_fits(ValidateFileUpload)

    def test_convert(self):
        resp = self.convert()
        self.assertEqual(resp.status_code, 200, resp.data)
        record = self.assert_fits(ConvertFileUpload)
        self.assertTrue(record.result.endswith("c" * 32 + ".rdf.xml"), record.result)

    def test_convert_stores_the_name_without_outer_spaces(self):
        resp = self.convert(cfilename=" " * 40 + "name")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.assert_fits(ConvertFileUpload).cfilename, "name")

    def test_convert_error(self):
        """The whole error message is kept."""
        error = {"status": 400, "context": {"error": "e" * 5000}}
        with mock.patch("api.views.core.license_convert_helper", return_value=error):
            resp = self.convert()
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.assert_fits(ConvertFileUpload).result, "e" * 5000)

    def test_compare(self):
        resp = self.client.post(
            reverse("compare-api"),
            {
                "file1": self.upload("SPDXRdfExample-v2.2.spdx.rdf"),
                "file2": self.upload("SPDXRdfExample-v2.3.spdx.rdf"),
                "rfilename": "r" * 32,
            },
            format="multipart",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assert_fits(CompareFileUpload)

    def post_names(self, name):
        """Send a file with this name to each endpoint, in each file field."""
        content = self.upload().read()
        for url, field, data in (
            ("validate-api", "file", {"format": "TAG"}),
            (
                "convert-api",
                "file",
                {"from_format": "TAG", "to_format": "RDFXML", "cfilename": "c"},
            ),
            (
                "compare-api",
                "file1",
                {"file2": SimpleUploadedFile("b.spdx", content), "rfilename": "r"},
            ),
            (
                "compare-api",
                "file2",
                {"file1": SimpleUploadedFile("a.spdx", content), "rfilename": "r"},
            ),
        ):
            file = SimpleUploadedFile(name, content)
            resp = self.client.post(
                reverse(url), {**data, field: file}, format="multipart"
            )
            yield url, field, resp

    def test_file_name_limit_is_unchanged(self):
        for url, field, resp in self.post_names("f" * 96 + ".spdx"):
            with self.subTest(url=url, field=field):
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(list(resp.data), [field])

    def test_file_name_with_too_many_bytes(self):
        """95 characters, but 275 bytes: a disk on Linux cannot store this name."""
        for url, field, resp in self.post_names("\u6587" * 90 + ".spdx"):
            with self.subTest(url=url, field=field):
                self.assertEqual(resp.status_code, 400)
                self.assertEqual(list(resp.data), [field])

    def test_long_file_name_in_another_script(self):
        """83 characters and 239 bytes, which a disk can store."""
        resp = self.client.post(
            reverse("validate-api"),
            {
                "file": SimpleUploadedFile(
                    "\u6587" * 78 + ".spdx", self.upload().read()
                ),
                "format": "TAG",
            },
            format="multipart",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assert_fits(ValidateFileUpload)
