import pytest

from core.contracts import Rect
from intel.rules import context, detect


# At least 20 positive test strings (all fake/synthetic data)
POSITIVE_CASES = [
    ("alice.example@testmail.org", "email"),
    ("Contact support+billing@example-corp.co.in today", "email"),
    ("+91 98765 43210", "phone"),
    ("9876543210", "phone"),
    ("+1 (415) 555-0199", "phone"),
    ("+44 20 7946 0958", "phone"),
    ("4532 0151 1283 0366", "card"),
    ("4532-0151-1283-0366", "card"),
    ("2345 6789 0123", "aadhaar"),
    ("234567890123", "aadhaar"),
    ("ABCDE1234F", "pan"),
    ("ABCDE 1234 F", "pan"),
    ("sk-proj-abc123DEF456ghi789jkl012", "api_key"),
    ("sk - proj - abc123 DEF456 ghi789 jkl012", "api_key"),
    ("AKIAIOSFODNN7EXAMPLE", "api_key"),
    ("ghp_1234567890abcdefghijKLMN", "api_key"),
    ("AIzaSyD-fakeKeyForTesting1234567890abcdef", "api_key"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sIgNaTuRe12345", "jwt"),
    ("postgresql://demo_user:fakePass123@localhost:5432/mydb", "db_url"),
    ("mongodb+srv://admin:notRealPwd@cluster0.example.net/test", "db_url"),
    ("-----BEGIN RSA PRIVATE KEY-----", "private_key"),
    ("Password: FakePassword!9", "credential"),
    ("Your OTP is 482910", "credential"),
    ("PIN: 1234", "credential"),
    ("Account balance: ₹12,500.50", "financial"),
    ("Available balance $4,200.00", "financial"),
    ("Salary credited Rs. 85000", "financial"),
]

# At least 10 negative test strings
NEGATIVE_CASES = [
    "",
    "   ",
    "482910",  # bare 6-digit number with no label
    "560001",  # postal code with no label
    "The quick brown fox jumps over the lazy dog",
    "Release notes for version 2.4.1 are available",
    "4532 0151 1283 0367",  # fails Luhn check
    "123456789012",  # starts with 1 (invalid Aadhaar)
    "Enter your password in the field below",  # label only, no value
    "The weather is ₹sunny today",  # no amount
    "Price: $49.99 for annual plan",  # amount without financial word
    "Meeting moved to Thursday at 3:00 PM",
    "Click Save to apply changes",
]


@pytest.mark.parametrize("text,expected", POSITIVE_CASES)
def test_detect_positive(text, expected):
    assert detect(text) == expected


@pytest.mark.parametrize("text", NEGATIVE_CASES)
def test_detect_negative(text):
    assert detect(text) is None


def test_context_marks_same_row_value_as_sensitive():
    lines = [
        (Rect(10, 100, 90, 20), "Password:", 0.99),
        (Rect(115, 100, 130, 20), "sUpErSeCrEt!", 0.95),
        (Rect(10, 300, 120, 20), "Weather Today", 0.99),
    ]
    hits = context(lines)
    assert hits == {1: "credential"}


def test_context_keeps_partially_overlapping_value_sensitive():
    lines = [(Rect(10, 100, 100, 20), 'Password:', .99),
             (Rect(105, 100, 130, 20), 'fakeSecret123', .95)]
    assert context(lines).get(1) == 'credential'


def test_context_marks_value_directly_below_label():
    lines = [
        (Rect(40, 50, 150, 22), "Account Balance", 0.99),
        (Rect(40, 80, 120, 24), "₹84,320.00", 0.96),
        (Rect(40, 260, 160, 22), "Unrelated headline", 0.99),
    ]
    hits = context(lines)
    assert hits == {1: "financial"}


def test_context_does_not_treat_next_field_label_as_previous_value():
    lines = [
        (Rect(10, 100, 100, 20), 'Account Balance:', .99),
        (Rect(180, 100, 100, 20), '$100.00', .99),
        (Rect(10, 148, 100, 20), 'Card Number:', .99),
        (Rect(180, 148, 150, 20), '4532 0151 1283 0366', .99),
    ]
    hits = context(lines)
    assert 2 not in hits
    assert 1 in hits and 3 in hits


def test_context_keeps_label_shaped_value_below_a_password_sensitive():
    lines = [(Rect(10, 100, 100, 20), 'Password:', .99),
             (Rect(10, 130, 100, 20), 'Email', .99)]
    assert context(lines).get(1) == 'credential'
