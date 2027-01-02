# SPDX-FileCopyrightText: 2026-present SPDX Contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""API results must fit in their database columns.

PostgreSQL rejects a value that is longer than its column. SQLite, which the
tests use by default, stores it without an error, so check the lengths here.
"""

import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from api.models import CompareFileUpload, ConvertFileUpload, ValidateFileUpload
from tests.test_helpers import getExamplePath

# For each endpoint: model, file fields, and other data with the longest names
APIS = {
    "validate": (ValidateFileUpload, ["file"], {"format": "RDFXML"}),
    "convert": (
        ConvertFileUpload,
        ["file"],
        {"from_format": "RDFXML", "to_format": "TAG", "cfilename": "n" * 32},
    ),
    "compare": (CompareFileUpload, ["file1", "file2"], {"rfilename": "n" * 32}),
}


class ResultColumnTests(APITestCase):
    def setUp(self):
        media = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media))
        self.client.force_login(User.objects.create_user(username="u" * 150))

    def post(self, api, names=None, **changes):
        """Call an endpoint. `names` maps file fields to file names."""
        _, fields, data = APIS[api]
        for field in fields:
            version = "2.3" if field == "file2" else "2.2"
            example = Path(getExamplePath(f"SPDXRdfExample-v{version}.spdx.rdf"))
            name = (names or {}).get(field, "a.rdf")
            data = {**data, field: SimpleUploadedFile(name, example.read_bytes())}
        return self.client.post(
            reverse(f"{api}-api"), {**data, **changes}, format="multipart"
        )

    def assert_fits(self, api):
        """Check the last record against its columns, and return it."""
        record = APIS[api][0].objects.latest("id")
        for field in record._meta.concrete_fields:  # pylint: disable=protected-access
            if field.max_length:
                length = len(str(getattr(record, field.attname) or ""))
                self.assertLessEqual(length, field.max_length, field.name)
        return record

    def test_longest_names_fit(self):
        longest = "f" * 96 + ".rdf"  # 100 characters
        most_bytes = "\u6587" * 81 + ".rdf"  # 247 bytes in 85 characters
        for api, name in (*((api, longest) for api in APIS), ("validate", most_bytes)):
            with self.subTest(api=api, name=name):
                resp = self.post(api, dict.fromkeys(APIS[api][1], name))
                self.assertEqual(resp.status_code, 200, resp.data)
                self.assert_fits(api)

    def test_too_long_file_names_are_refused(self):
        # 101 characters, and 248 bytes in 86 characters
        for name in ("f" * 97 + ".rdf", "\u6587" * 81 + "f.rdf"):
            for api, (_, fields, _) in APIS.items():
                for field in fields:
                    with self.subTest(api=api, field=field, name=name):
                        resp = self.post(api, {field: name})
                        self.assertEqual(resp.status_code, 400)
                        self.assertEqual(list(resp.data), [field])

    def test_output_name_is_stored_without_outer_spaces(self):
        for api, field in (("convert", "cfilename"), ("compare", "rfilename")):
            with self.subTest(api=api):
                resp = self.post(api, **{field: " " * 40 + "n" * 32})
                self.assertEqual(resp.status_code, 200, resp.data)
                record = self.assert_fits(api)
                self.assertEqual(getattr(record, field), "n" * 32)
                self.assertIn("/" + "n" * 32 + ".", record.result)

    def test_long_error_message_is_kept(self):
        error = {"status": 400, "context": {"error": "e" * 5000}}
        for api in ("convert", "compare"):
            with (
                self.subTest(api=api),
                mock.patch(f"api.views.core.license_{api}_helper", return_value=error),
            ):
                self.assertEqual(self.post(api).status_code, 400)
                self.assertEqual(self.assert_fits(api).result, "e" * 5000)
