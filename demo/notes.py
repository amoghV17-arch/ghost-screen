"""Demo developer notes — obviously fake data for GhostScreen privacy testing."""

# Public documentation note:
# Run pytest -k smoke to execute only the fast unit test suite.
# Keyboard shortcut Ctrl+S saves the active editor buffer to disk.
# Python functions return None when there is no explicit return statement.

APP_NAME = "GhostScreen Demo Notes"
VERSION = "1.0.0-fake"

# Fake secrets below — must be detected and covered by rules + context.
OPENAI_API_KEY = "sk-proj-fakeDemoKey1234567890abcdefGHIJ"
AWS_ACCESS_KEY_ID = "AKIAIOSFODNN7EXAMPLE"
GITHUB_TOKEN = "ghp_0000000000fakeDemoToken999999"
DATABASE_URL = "postgresql://demo_user:fakePass123@localhost:5432/demo_db"
SUPPORT_EMAIL = "demo.owner@example-notes.test"
ADMIN_PHONE = "+91 98765 43210"
DEMO_PASSWORD = "NotARealPassword!42"


def format_greeting(name: str) -> str:
    """Public helper function: returns a simple greeting string."""
    return f"Hello, {name}! Read the getting started guide in the docs."
