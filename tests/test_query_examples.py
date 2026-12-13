"""Execute the shipped partner/startup SQL example against a small edge table."""

import json
import re
import sqlite3
import unittest
from pathlib import Path


class QueryExamplesTests(unittest.TestCase):
    def test_partner_links_count_distinct_startups_only(self):
        source = (Path(__file__).resolve().parents[1] / "web/query.js").read_text()
        example = re.search(
            r'''label: 'Startup portfolio and support links by partner',\s*sql: ("[^"\n]*")''',
            source,
        )
        self.assertIsNotNone(example)
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE edges(source TEXT, target TEXT, kind TEXT)")
            db.executemany("INSERT INTO edges VALUES (?, ?, ?)", [
                ("partner:one", "startup:a", "listed_in_portfolio"),
                ("partner:one", "startup:a", "supports"),
                ("partner:one", "startup:b", "supports"),
                ("partner:one", "programme:b", "supports"),
                ("startup:one", "startup:a", "supports"),
                ("partner:only-programmes", "programme:c", "supports"),
                ("partner:two", "startup:c", "listed_in_portfolio"),
                ("partner:two", "startup:d", "participated_in"),
            ])
            self.assertEqual(db.execute(json.loads(example[1])).fetchall(), [
                ("partner:one", 2),
                ("partner:two", 1),
            ])
