"""Settings for pytest: no .env needed, never calls real providers."""

import os

os.environ.setdefault("DJANGO_DEBUG", "1")
os.environ.setdefault("DJANGO_SECRET_KEY", "test-only")
os.environ["TOMTOM_API_KEY"] = "test-key"

from .settings import *  # noqa: F403

ALLOWED_HOSTS = ["testserver", "localhost"]
