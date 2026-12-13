import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fiola.research import search, store


class ResearchCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_source_backed_cache_is_reusable_and_expires(self):
        stored = store(self.root, "FastAPI SQLite", "Use a local SQLite database.",
                       ["https://fastapi.tiangolo.com/", "https://sqlite.org/"], ttl_days=3)
        rows = search(self.root, "FastAPI SQLite", now=datetime.now(timezone.utc))
        self.assertEqual(rows[0]["content_hash"], stored["content_hash"])
        self.assertEqual(len(rows[0]["sources"]), 2)
        future = datetime.now(timezone.utc) + timedelta(days=5)
        self.assertEqual(search(self.root, "FastAPI SQLite", now=future), [])

    def test_cache_requires_sources_and_scrubs_secret_patterns(self):
        with self.assertRaises(ValueError):
            store(self.root, "question", "summary", [])
        result = store(self.root, "API setup", "Use api_key=supersecret in environment", ["https://example.com"])
        row = search(self.root, "API setup")[0]
        self.assertNotIn("supersecret", row["summary"])
        self.assertTrue(result["content_hash"])

