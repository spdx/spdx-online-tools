# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Tests that the license database has license and exception IDs that were new
in the SPDX License List version that it claims, which is the version shown
on the About page, and in the versions before it.

These tests are with the API tests because the API tests already build the
database.
"""

# The function that builds the database is internal to app.utils
# pylint: disable=protected-access

from unittest import skipIf

import valkey
from django.test import TestCase
from django.urls import reverse

from app import utils
from config.secret import getValkeyHost
from tests.test_helpers import isValkeyAvailable

# SPDX License List versions, each with an ID that was new in that version.
# When a new version of the list is released, add at least one of its new IDs here.
# Until then, the test checks the IDs of the earlier versions only.
NEW_IDS_BY_VERSION = (
    ("3.29.0", "Bugroff"),
    ("3.29.0", "Google-Patent-WebM"),  # exception
    ("3.28.0", "Advanced-Cryptics-Dictionary"),
    ("3.27.0", "BSD-2-Clause-pkgconf-disclaimer"),
    ("3.27.0", "CryptoSwift"),
    ("3.27.0", "DocBook-DTD"),
    ("3.26.0", "MIPS"),
)


def _version_tuple(version):
    """Return the version as at least three numbers, so that 3.29 equals 3.29.0."""
    parts = [int(part) for part in version.split(".")]
    return tuple(parts + [0] * (3 - len(parts)))


@skipIf(not isValkeyAvailable(), "Valkey is not available")
class LicenseDatabaseFreshnessTestCase(TestCase):
    """Tests the license database that the app uses, built from the SPDX License List."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.licenses = valkey.StrictRedis(
            host=getValkeyHost(), port=6379, db=0, protocol=2
        )
        if not cls.licenses.dbsize():
            # The app builds an empty database on the first license check, from
            # the SPDX License List on spdx.org. Do the same here, so that this
            # test does not need another test to run first.
            metadata = valkey.StrictRedis(
                host=getValkeyHost(), port=6379, db=1, protocol=2
            )
            utils._ensure_license_db_current(cls.licenses, metadata)

    def test_database_has_ids_of_claimed_version(self):
        """IDs that were new in the claimed version, or before, are in the database"""
        resp = self.client.get(reverse("about"), follow=True, secure=True)
        self.assertEqual(resp.status_code, 200)
        claimed_version = resp.context["license_list_version"]
        self.assertRegex(
            claimed_version,
            r"^\d+(\.\d+)+$",
            "The About page shows no SPDX License List version",
        )
        checked = 0
        for version, license_id in NEW_IDS_BY_VERSION:
            if _version_tuple(version) > _version_tuple(claimed_version):
                continue
            checked += 1
            with self.subTest(version=version, license_id=license_id):
                self.assertTrue(
                    self.licenses.exists(license_id),
                    f"The database claims SPDX License List {claimed_version}, "
                    f"but {license_id} from {version} is missing",
                )
        self.assertGreater(checked, 0, f"No known ID for {claimed_version} or before")
