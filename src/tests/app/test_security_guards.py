# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Guards against security mistakes that are easy to reintroduce.

These tests read templates and the URL configuration only: no database,
Java, Valkey, or network. If one fails, fix the code. Extend an allowlist
only when the exception is intended, and say why.
"""

import re

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import URLResolver, get_resolver
from rest_framework.permissions import AllowAny

# Templates allowed to disable escaping.
UNESCAPED_TEMPLATES = {
    "registration/password_reset_confirm.html",  # help text built by Django
    "registration/password_reset_email.html",  # plain-text email
}

# REST endpoints that anonymous users may call.
PUBLIC_API_ROUTES = {
    "api/",  # Swagger UI
    "api/schema/",
    "api/schema/redoc/",
}
# OAuth endpoints: the caller is not logged in yet.
PUBLIC_API_PREFIXES = ("auth/",)

# Also finds "id = {{ x }}", "href=/app/{{ x }}" and "class={% if x %}"
UNQUOTED_ATTRIBUTE = re.compile(r"""\s[\w:-]+\s*=\s*[^\s"'<>=]*\{[{%]""")
UNESCAPED_OUTPUT = re.compile(r"\|\s*safe(seq)?\b|\{%\s*autoescape\s+off")


def find_in_templates(pattern):
    """Yield (template name, "name:line: source") for each matching line."""
    root = settings.TEMPLATE_DIR
    for path in sorted(root.rglob("*.html")):
        name = path.relative_to(root).as_posix()
        for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            if pattern.search(line):
                yield name, f"{name}:{number}: {line.strip()}"


def iter_routes(patterns, prefix=""):
    """Yield (route, callback) for every URL pattern, including nested ones."""
    for entry in patterns:
        route = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            yield from iter_routes(entry.url_patterns, route)
        else:
            yield route, entry.callback


class TemplateGuards(SimpleTestCase):
    maxDiff = None  # always list every offending line

    def test_attribute_values_are_quoted(self):
        """Escaping does not protect value={{ x }}: a space adds an attribute."""
        found = [hit for _, hit in find_in_templates(UNQUOTED_ATTRIBUTE)]
        self.assertEqual(found, [], 'Write attr="{{ value }}", with quotes')

    def test_output_is_escaped(self):
        found = [
            hit
            for name, hit in find_in_templates(UNESCAPED_OUTPUT)
            if name not in UNESCAPED_TEMPLATES
        ]
        self.assertEqual(found, [], "Unescaped output can run user-supplied HTML")


class ApiPermissionGuards(SimpleTestCase):
    maxDiff = None  # always list every offending line

    def test_api_routes_require_permission(self):
        """A new REST route must not be public by accident."""
        public = []
        for route, callback in iter_routes(get_resolver().url_patterns):
            view = getattr(callback, "cls", None)
            permissions = getattr(view, "permission_classes", None)
            if permissions is None:  # not a REST framework view
                continue
            if route in PUBLIC_API_ROUTES or route.startswith(PUBLIC_API_PREFIXES):
                continue
            if not permissions or AllowAny in permissions:
                public.append(route)
        self.assertEqual(public, [], "These REST routes are open to anyone")
