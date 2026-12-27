from html.parser import HTMLParser
from pathlib import Path


class TextOutsideMasks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.outside = []

    def handle_starttag(self, tag, attrs):
        if self.depth:
            self.depth += 1
        elif any(name == 'data-demo-sensitive' for name, _ in attrs):
            self.depth = 1

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        if self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.outside.append(data)


def outside_text(name):
    parser = TextOutsideMasks()
    parser.feed((Path(__file__).resolve().parents[1] / 'demo' / name).read_text(encoding='utf-8'))
    return ' '.join(parser.outside)


def test_bank_private_examples_are_masked():
    text = outside_text('bank.html')
    for private in ('42,800.25', '1,250.00', '4532 0151', 'ABCDE1234F', '2345 6789',
                    'fake.demo@example-bank.test', '98765 43210', '482910',
                    'Salary credited', 'Minimum payment due'):
        assert private not in text
    assert 'Account Balance:' in text


def test_chat_private_examples_are_masked():
    text = outside_text('chat.html')
    for private in ('Fake Alice', 'Fake Bob', 'our breakup', 'FakeChatPassword!9',
                    'lend me some money', 'restructuring will consolidate'):
        assert private not in text
    assert 'Public Release Notes' in text
