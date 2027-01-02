# SPDX-FileCopyrightText: 2017-present SPDX Contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0

"""
Django settings for project src.

For more information on this file, see
https://docs.djangoproject.com/en/6.0/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/6.0/ref/settings/
"""

import os
from pathlib import Path
from config.secret import (
    getGithubKey,
    getGithubSecret,
    getSecretKey,
    getOauthToolKitAppID,
    getOauthToolKitAppSecret,
    getDiffRepoGitToken,
    getDiffRepoWithOwner,
)
from config.version import spdx_online_tools_version

# Build paths inside the project like this: BASE_DIR / 'subdir'
BASE_DIR = Path(__file__).resolve().parent.parent
APP_DIR = BASE_DIR / 'app'
API_DIR = BASE_DIR / 'api'
TEMPLATE_DIR = APP_DIR / 'templates'
EXAMPLES_DIR = BASE_DIR / 'examples'

LICENSE_PROD_REPO_NAME = "license-list-XML"
LICENSE_TEST_REPO_NAME = "TEST-LicenseList-XML"
DEV_REPO_URL = 'https://api.github.com/repos/spdx/{0}'.format(LICENSE_TEST_REPO_NAME)
PROD_REPO_URL = 'https://api.github.com/repos/spdx/{0}'.format(LICENSE_PROD_REPO_NAME)
REPO_URL = DEV_REPO_URL
LICENSE_REPO_NAME = LICENSE_TEST_REPO_NAME

NAMESPACE_REPO_NAME = "license-namespace"
NAMESPACE_TEST_REPO = "license-namespace-test"
NAMESPACE_DEV_REPO_URL = 'https://api.github.com/repos/spdx/{0}'.format(NAMESPACE_TEST_REPO)
NAMESPACE_PROD_REPO_URL = 'https://api.github.com/repos/spdx/{0}'.format(NAMESPACE_REPO_NAME)
NAMESPACE_REPO_URL = NAMESPACE_DEV_REPO_URL

# Settings for license request diff image repo
DIFF_REPO_WITH_OWNER = getDiffRepoWithOwner()
DIFF_REPO_GIT_TOKEN = getDiffRepoGitToken()

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/6.0/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = getSecretKey()

# Set the secure proxy SSL header for operation in the AWS deployment environment
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get(key='DEBUG', default=1) == 1

if not DEBUG:
    REPO_URL = PROD_REPO_URL
    NAMESPACE_REPO_URL = NAMESPACE_PROD_REPO_URL
    LICENSE_REPO_NAME = LICENSE_PROD_REPO_NAME

ALLOWED_HOSTS = ['*']

if not DEBUG:
    ALLOWED_HOSTS = ['.tools.spdx.org', '52.32.53.255', '13.57.134.254']
    # Force HTTPS redirects for OAuth in production
    SECURE_SSL_REDIRECT = True
    SOCIAL_AUTH_REDIRECT_IS_HTTPS = True
    USE_X_FORWARDED_HOST = True
    CSRF_TRUSTED_ORIGINS = ['https://*.spdx.org']


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'app',
    'api',
    'rest_framework',
    'drf_spectacular',
    'social_django',
    'oauth2_provider',
    'drf_social_oauth2',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'social_django.middleware.SocialAuthExceptionMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [TEMPLATE_DIR], # to enable registration templates overriding
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'social_django.context_processors.backends',
                'social_django.context_processors.login_redirect',
                'app.context_processors.tool_versions',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': os.environ.get(key='SQL_ENGINE', default='django.db.backends.sqlite3'),
        'NAME': os.environ.get(key='SQL_DATABASE', default=str(BASE_DIR / 'db.sqlite3')),
        'USER': os.environ.get(key='SQL_USER', default='user'),
        'PASSWORD': os.environ.get(key='SQL_PASSWORD', default='password'),
        'HOST': os.environ.get(key='SQL_HOST', default='localhost'),
        'PORT': os.environ.get(key='SQL_PORT', default='5432'),
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

AUTHENTICATION_BACKENDS = [
    'social_core.backends.github.GithubOAuth2',
    'django.contrib.auth.backends.ModelBackend',
    'drf_social_oauth2.backends.DjangoOAuth2',
]

SOCIAL_AUTH_PIPELINE = (
    'social_core.pipeline.social_auth.social_details',
    'social_core.pipeline.social_auth.social_names',
    'social_core.pipeline.social_auth.social_uid',
    'social_core.pipeline.social_auth.auth_allowed',
    'social_core.pipeline.social_auth.social_user',
    'social_core.pipeline.user.get_username',
    'social_core.pipeline.user.create_user',
    'app.utils.save_profile',
    'social_core.pipeline.social_auth.associate_user',
    'social_core.pipeline.social_auth.load_extra_data',
    'social_core.pipeline.user.user_details',
)

SOCIAL_AUTH_GITHUB_KEY = getGithubKey()
SOCIAL_AUTH_GITHUB_SECRET = getGithubSecret()
SOCIAL_AUTH_GITHUB_SCOPE = ['public_repo', 'user:email']

# Internationalization

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)
# STATIC_ROOT is used by collectstatic
# These paths should match with the paths in the Docker compose file

STATIC_URL = '/static/'
PROJECT_ROOT = BASE_DIR.parent
print("PROJECT_ROOT:", PROJECT_ROOT)

STATIC_PATH = PROJECT_ROOT / 'static'
STATIC_ROOT = STATIC_PATH
print("STATIC_ROOT:", STATIC_ROOT)

# Ensure that STATICFILES_DIRS does not include the same directory
# as STATIC_ROOT. You should only list directories that are not
# already covered by STATIC_ROOT.

# STATICFILES_DIRS = [
# 	STATIC_PATH,
# ]

# Media files (Downloadable files)
# These paths should match with the paths in the Docker compose file

MEDIA_URL = '/media/'
MEDIA_ROOT = PROJECT_ROOT / 'media'
print("MEDIA_ROOT:", MEDIA_ROOT)

FIXTURE_DIRS = [
    BASE_DIR / 'tests' / 'fixtures',
]

LICENSE_ROOT = '/_license-list-data/current/'
print("LICENSE_ROOT:", LICENSE_ROOT)

# Rest API framework

REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ),
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'oauth2_provider.contrib.rest_framework.OAuth2Authentication',
        'drf_social_oauth2.authentication.SocialAuthentication',
        'rest_framework.authentication.BasicAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SPDX Online Tools REST API",
    "DESCRIPTION": (
        "## Authentication\n\n"
        "All endpoints require authentication. Authenticate via:\n\n"
        "- **Session cookie** — log in at [`/app/login/`](/app/login/) "
        "and include the session cookie.\n"
        "- **OAuth2 Bearer token** — exchange a GitHub OAuth access token at "
        "[`/auth/convert-token/`](/auth/convert-token/) for an OAuth2 token, "
        " then pass it as `Authorization: Bearer <token>`.\n\n"
        "## Known limitations\n\n"
        "- All uploads must be `multipart/form-data`; JSON body is not supported.\n"
        "- The `result` field in validate responses is truncated at 128 characters.\n"
    ),
    "VERSION": spdx_online_tools_version,
    "SERVE_INCLUDE_SCHEMA": False,
    "CONTACT": {
        "name": "SPDX Online Tools",
        "url": "https://github.com/spdx/spdx-online-tools/",
    },
    "LICENSE": {
        "name": "Apache-2.0",
        "url": "https://www.apache.org/licenses/LICENSE-2.0",
    },
    "EXTERNAL_DOCS": {
        "url": "https://spdx.org/specifications",
        "description": "SPDX specification",
    },
    "TAGS": [
        {
            "name": "SBOM",
            "description": "Validate, convert, and compare SPDX documents.",
        },
        {
            "name": "License",
            "description": "Match license text against the SPDX License List. Submit new licenses for inclusion in the list.",
        },
    ],
    "ENUM_NAME_OVERRIDES": {
        "SpdxFormatEnum": [
            "TAG",
            "RDFXML",
            "RDFTTL",
            "JSON",
            "XML",
            "YAML",
            "XLS",
            "XLSX",
            "JSONLD",
        ],
    },
    "PREPROCESSING_HOOKS": [
        "api.spectacular.preprocess_exclude_internal_paths",
    ],
}

# To avoid unwanted migrations in the future, either explicitly set DEFAULT_AUTO_FIELD to AutoField
DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

# Absolute Path for tool.jar
# The online tool uses the released SPDX Java Tools JAR from
# https://github.com/spdx/tools-java/releases
# Uses the "jar-with-dependencies" version.
# Rename it to tool.jar and place it in the src/ directory of spdx-online-tools.

JAR_ABSOLUTE_PATH = BASE_DIR / "tool.jar"
print("JAR_ABSOLUTE_PATH:", JAR_ABSOLUTE_PATH)
# URL Path Variables

LOGIN_REDIRECT_URL = "/app/"
REGISTER_REDIRECT_URL = "/app/login/"
LOGIN_URL = "/app/login/"
HOME_URL="/app/"

# oauthtoolkit app credentials
OAUTHTOOLKIT_APP_CLIENT_ID = getOauthToolKitAppID()
OAUTHTOOLKIT_APP_CLIENT_SECRET = getOauthToolKitAppSecret()
BACKEND = 'github'
DRFSO2_PROPRIETARY_BACKEND_NAME = 'Github'
DRFSO2_URL_NAMESPACE = 'github_social'

# Online tool usage without login
ANONYMOUS_LOGIN_ENABLED = True

# Password reset link expiration limit (in seconds)
PASSWORD_RESET_TIMEOUT = 259200  # 3 days in seconds

# this will output emails in the console.
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
# change to EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
# after configuring the smtp correctly

# EMAIL_HOST = 'smtp.<smtp provider>.com'
# EMAIL_PORT = 587
# EMAIL_HOST_USER = 'email@<smtp provider>.com'
# EMAIL_HOST_PASSWORD = 'password'
# EMAIL_USE_TLS = True
# DEFAULT_FROM_EMAIL = 'SPDX Team <noreply@spdx.com>'
