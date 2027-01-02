# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Tests for keeping the license database up to date: that it is built when
it is empty or its metadata is incomplete, and rebuilt when a newer SPDX
License List is out, which is checked at most once a week.
"""

# The function under test is internal to app.utils
# pylint: disable=protected-access

import datetime
from unittest.mock import patch

from django.test import SimpleTestCase

from app import utils


class FakeValkey:
    """In-memory stand-in for a Valkey database, returning bytes like Valkey."""

    def __init__(self, **data):
        self.data = {}
        for key, value in data.items():
            self.set(key, value)

    def get(self, key):
        """Return the value of the key as bytes, or None."""
        return self.data.get(key)

    def set(self, key, value):
        """Store the value of the key."""
        self.data[key] = value if isinstance(value, bytes) else value.encode()

    def keys(self, _pattern="*"):
        """Return all the keys as bytes."""
        return [key.encode() for key in self.data]


def _days_ago(days):
    now = datetime.datetime.now(datetime.timezone.utc)
    return (now - datetime.timedelta(days=days)).isoformat()


class EnsureLicenseDatabaseCurrentTestCase(SimpleTestCase):
    """Tests for utils._ensure_license_db_current, without Valkey or network."""

    def setUp(self):
        build_patcher = patch("app.utils.build_spdx_licenses")
        self.build_mock = build_patcher.start()
        self.addCleanup(build_patcher.stop)
        fetch_patcher = patch(
            "app.utils._fetch_remote_license_info",
            return_value=("3.29.0", "2026-09-16T00:00:00Z"),
        )
        self.fetch_mock = fetch_patcher.start()
        self.addCleanup(fetch_patcher.stop)
        self.licenses = FakeValkey(MIT="license text")

    def _metadata(self, version="3.28.0", last_checked=None):
        metadata = FakeValkey(
            license_list_version=version,
            license_list_release_date="2026-02-20T00:00:00Z",
            license_db_last_updated=_days_ago(30),
        )
        if last_checked:
            metadata.set("license_db_last_checked", last_checked)
        return metadata

    def _assert_checked_just_now(self, metadata):
        last_checked = datetime.datetime.fromisoformat(
            metadata.get("license_db_last_checked").decode()
        )
        self.assertLess(
            abs(datetime.datetime.now(datetime.timezone.utc) - last_checked),
            datetime.timedelta(minutes=1),
        )

    def test_empty_database_is_built(self):
        """An empty database is built and its version is recorded"""
        metadata = FakeValkey()
        utils._ensure_license_db_current(FakeValkey(), metadata)
        self.build_mock.assert_called_once()
        self.assertEqual(metadata.get("license_list_version"), b"3.29.0")
        self.assertEqual(
            metadata.get("license_list_release_date"), b"2026-09-16T00:00:00Z"
        )
        self.assertIsNotNone(metadata.get("license_db_last_updated"))

    def test_empty_database_is_built_even_if_version_check_fails(self):
        """An empty database is built when the version is not known"""
        self.fetch_mock.return_value = ("", "")
        metadata = FakeValkey()
        utils._ensure_license_db_current(FakeValkey(), metadata)
        self.build_mock.assert_called_once()
        self.assertIsNone(metadata.get("license_list_version"))
        self.assertIsNone(metadata.get("license_list_release_date"))
        self.assertIsNotNone(metadata.get("license_db_last_updated"))

    def test_empty_database_with_recorded_version_is_built(self):
        """An empty database is built even if a version was recorded and checked"""
        metadata = self._metadata(version="3.29.0", last_checked=_days_ago(1))
        utils._ensure_license_db_current(FakeValkey(), metadata)
        self.build_mock.assert_called_once()

    def test_database_without_metadata_is_built(self):
        """A database with no recorded metadata is rebuilt"""
        metadata = FakeValkey()
        utils._ensure_license_db_current(self.licenses, metadata)
        self.build_mock.assert_called_once()
        self.assertEqual(metadata.get("license_list_version"), b"3.29.0")

    def test_database_with_incomplete_metadata_is_built(self):
        """A database that lacks any one part of its metadata is rebuilt"""
        for key in (
            "license_list_version",
            "license_list_release_date",
            "license_db_last_updated",
        ):
            with self.subTest(missing=key):
                self.build_mock.reset_mock()
                metadata = self._metadata(version="3.29.0", last_checked=_days_ago(1))
                del metadata.data[key]
                utils._ensure_license_db_current(self.licenses, metadata)
                self.build_mock.assert_called_once()
                self.assertIsNotNone(metadata.get(key))

    def test_newer_version_rebuilds_database(self):
        """A newer SPDX License List rebuilds the database"""
        metadata = self._metadata(version="3.28.0", last_checked=_days_ago(8))
        utils._ensure_license_db_current(self.licenses, metadata)
        self.build_mock.assert_called_once()
        self.assertEqual(metadata.get("license_list_version"), b"3.29.0")
        self.assertEqual(
            metadata.get("license_list_release_date"), b"2026-09-16T00:00:00Z"
        )

    def test_versions_are_compared_as_numbers(self):
        """3.10.0 is newer than 3.9.0"""
        self.fetch_mock.return_value = ("3.10.0", "2027-01-01T00:00:00Z")
        metadata = self._metadata(version="3.9.0")
        utils._ensure_license_db_current(self.licenses, metadata)
        self.build_mock.assert_called_once()
        self.assertEqual(metadata.get("license_list_version"), b"3.10.0")

    def test_same_version_does_not_rebuild_database(self):
        """The same SPDX License List version does not rebuild the database"""
        metadata = self._metadata(version="3.29.0", last_checked=_days_ago(8))
        utils._ensure_license_db_current(self.licenses, metadata)
        self.fetch_mock.assert_called_once()
        self.build_mock.assert_not_called()
        self._assert_checked_just_now(metadata)

    def test_older_version_does_not_rebuild_database(self):
        """An older SPDX License List version does not rebuild the database"""
        self.fetch_mock.return_value = ("3.28.0", "2026-01-15T00:00:00Z")
        metadata = self._metadata(version="3.29.0", last_checked=_days_ago(8))
        utils._ensure_license_db_current(self.licenses, metadata)
        self.fetch_mock.assert_called_once()
        self.build_mock.assert_not_called()
        self.assertEqual(metadata.get("license_list_version"), b"3.29.0")
        self.assertEqual(
            metadata.get("license_list_release_date"), b"2026-02-20T00:00:00Z"
        )
        self._assert_checked_just_now(metadata)

    def test_version_is_checked_at_most_once_a_week(self):
        """No version check within a week of the last one"""
        last_checked = _days_ago(6)
        metadata = self._metadata(version="3.28.0", last_checked=last_checked)
        utils._ensure_license_db_current(self.licenses, metadata)
        self.fetch_mock.assert_not_called()
        self.build_mock.assert_not_called()
        self.assertEqual(metadata.get("license_db_last_checked"), last_checked.encode())

    def test_unreadable_last_check_time_checks_version(self):
        """The version is checked when the time of the last check cannot be read"""
        metadata = self._metadata(version="3.28.0", last_checked="not a date")
        utils._ensure_license_db_current(self.licenses, metadata)
        self.fetch_mock.assert_called_once()
        self.build_mock.assert_called_once()
        self.assertEqual(metadata.get("license_list_version"), b"3.29.0")
        self._assert_checked_just_now(metadata)

    def test_failed_version_check_does_not_rebuild_database(self):
        """A failed version check does not rebuild the database"""
        self.fetch_mock.return_value = ("", "")
        metadata = self._metadata(version="3.28.0", last_checked=_days_ago(8))
        utils._ensure_license_db_current(self.licenses, metadata)
        self.fetch_mock.assert_called_once()
        self.build_mock.assert_not_called()
        self.assertEqual(metadata.get("license_list_version"), b"3.28.0")
        self._assert_checked_just_now(metadata)
