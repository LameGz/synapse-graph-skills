import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "synapse-graph-memory" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from model import Invalid, Record, applies, day, doc_pointer, parse, relative, section_values, serialize


BODY = '\n## Rule\n\n保留："原值"\n\n    indented code\n\n## Why\n\n说明\n\n## Verify\n\n校验\n\n'
DATA = {
    "id": "rec_sample",
    "title": '  规则："原值"  ',
    "status": "active",
    "created": "2026-02-28",
    "updated": "2026-02-28",
    "evidence": ["https://example.com/issue/1", "docs/例子.md"],
    "applies_to": [r"src\**\*.ts", "contract:Refund"],
    "supersedes": [],
    "tags": ['"标签"', 'tag: value', "tabs\tbetween"],
}
PATH = ".synapse/records/rec_sample.md"


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.raw = serialize(Record(dict(DATA), BODY, PATH, {}))

    def test_unicode_frontmatter_and_body_round_trip(self):
        self.assertIn('title: "  规则：\\"原值\\"  "', self.raw)
        self.assertIn('  - "contract:Refund"', self.raw)
        result = parse("\ufeff" + self.raw.replace("\n", "\r\n"), PATH)
        self.assertEqual(result.data, DATA)
        self.assertEqual(result.body, BODY)
        self.assertEqual(serialize(result), self.raw)

    def test_body_sections_keep_nested_headings_and_markdown_indentation(self):
        rule = "    keep indentation\n\n### Detail\n\n~~~md\n## Why\n~~~"
        body = f"\n## Rule ##\n\n{rule}\n\n## Why\n\nReason.\n\n## Verify\n\nCheck.\n"
        record = Record(dict(DATA), body, PATH, {})
        self.assertEqual(parse(serialize(record), PATH).body, body)
        self.assertEqual(dict(section_values(body))["Rule"], rule)

    def test_plain_empty_list_and_optional_defaults(self):
        content = (
            "---\nid: rec_sample\ntitle: Draft\nstatus: draft\ncreated: 2024-02-29\n"
            "updated: 2026-02-28\nevidence: []\n---\n" + BODY
        )
        result = parse(content, PATH)
        for key in ("applies_to", "supersedes", "tags"):
            self.assertEqual(result.data[key], [])
        self.assertEqual(day("2024-02-29"), "2024-02-29")

    def test_rejects_malformed_records_with_locations(self):
        broken = {
            "duplicate field": self.raw.replace("status: active", "status: active\nstatus: active"),
            "unknown or duplicate field": self.raw.replace("status: active", "status: active\nlegacy: yes"),
            "indented list": self.raw.replace("supersedes: []", "supersedes: [a, b]"),
            "empty supersedes": self.raw.replace("supersedes: []", "supersedes:"),
            "field, list item": self.raw.replace("supersedes: []", "supersedes:\n    - rec_x"),
            "plain or JSON": self.raw.replace("supersedes: []", "supersedes:\n  - key: value"),
            "invalid calendar date: 2026-02-29": self.raw.replace("2026-02-28", "2026-02-29"),
            "YYYY-MM-DD": self.raw.replace("2026-02-28", "20260228"),
            "expected draft, active or expired": self.raw.replace("status: active", "status: superseded"),
            "missing closing": self.raw.rsplit("---", 1)[0].rstrip(),
            "body exceeds 30 lines": self.raw + "line\n" * 30,
            "expected nonempty": self.raw.replace("## Why", "## Verify"),
            "require evidence": self.raw.replace(
                'evidence:\n  - "https://example.com/issue/1"\n  - docs/例子.md', "evidence: []"),
        }
        for reason, content in broken.items():
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(Invalid, rf"{PATH}:\d+: format: .*{reason}"):
                    parse(content, PATH)

    def test_rejects_unsafe_project_paths(self):
        for value in ("/etc/passwd", r"\share\file", r"C:\file", "D:relative", "src/../file",
                      r"src\..\file", "//srv/share"):
            with self.subTest(value=value):
                for normalize in (relative, applies, lambda path: doc_pointer(path + ".md#Section")):
                    with self.assertRaises(ValueError):
                        normalize(value)
        with self.assertRaises(ValueError):
            applies("src/o**.ts")
        self.assertEqual(applies(r"src\**\*.ts"), "src/**/*.ts")

    def test_rejects_invalid_urls_chronology_preamble_and_unclosed_blocks(self):
        for bad_url in ("https://#", "http://?", "https://:", "https://example.com:99999/a"):
            with self.subTest(bad_url=bad_url):
                bad = self.raw.replace("https://example.com/issue/1", bad_url)
                with self.assertRaisesRegex(Invalid, "invalid HTTP"):
                    parse(bad, PATH)
        with self.assertRaisesRegex(Invalid, "updated cannot precede created"):
            parse(self.raw.replace("updated: 2026-02-28", "updated: 2026-02-27"), PATH)
        with self.assertRaisesRegex(Invalid, "before section heading"):
            parse(self.raw.replace("\n## Rule", "\nStray preamble\n\n## Rule"), PATH)
        unclosed = self.raw.replace("校验", "校验\n\n~~~md\nopen fence")
        with self.assertRaisesRegex(Invalid, "unclosed"):
            parse(unclosed, PATH)
        inline_bt = self.raw.replace('保留："原值"', '```inline``` must stay prose.')
        parsed = parse(inline_bt, PATH)
        self.assertEqual(dict(section_values(parsed.body))["Rule"].splitlines()[0],
                         "```inline``` must stay prose.")
        hr_after_list = self.raw.replace('保留："原值"', "- item one\n---")
        self.assertIn("- item one\n---", dict(section_values(parse(hr_after_list, PATH).body))["Rule"])


if __name__ == "__main__":
    unittest.main()
