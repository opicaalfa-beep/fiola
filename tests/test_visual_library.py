import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.visual_library import add_source, download_asset, import_asset, initialize, list_sources, queue_source, search, stats
from fiola.mcp_server import TOOLS, call_tool


class VisualLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "user-data" / "library"
        initialize(self.root, seed=False)
        self.source = add_source(self.root, {
            "id": "licensed-editorial-fixture", "name": "Licensed editorial fixture", "category": "visual_inspiration",
            "url": "https://example.test/editorial", "source_license": "per-asset review",
            "rights_status": "per_asset", "status": "link_only", "checked_on": "2026-12-12",
            "usage": {"local_reference": True}, "quality": {"documentation": 4},
            "metadata": {"allowed_download_hosts": ["example.test"], "direct_download_allowed": True},
        })
        self.image = Path(self.tmp.name) / "reference.png"
        from PIL import Image
        Image.new("RGB", (64, 48), "#355c7d").save(self.image)

    def tearDown(self):
        self.tmp.cleanup()

    def _metadata(self, **overrides):
        value = {
            "source_id": "licensed-editorial-fixture", "title": "Editorial magazine layout",
            "description": "Magazine homepage with typographic editorial layout and warm palette",
            "license": "CC-BY-4.0", "rights_status": "verified",
            "attribution": "Example creator, linked source", "evidence_url": "https://example.test/editorial/license",
            "permitted_uses": ["local_reference", "commercial"],
            "tags": ["product:editorial", "style:typography-led", "layout:asymmetric", "viewport:desktop"],
            "quality": {"visual_quality": 4, "license_clarity": 5},
            "attributes": {"product_type": "editorial", "industry": "publishing", "device_type": "desktop",
                           "visual_style": "typography-led", "layout_pattern": "asymmetric",
                           "component_types": ["article-card", "navigation"]},
        }
        value.update(overrides)
        return value

    def test_library_separates_sections_and_seeds_rights_reviewed_sources_only_as_metadata(self):
        result = initialize(self.root, seed=True)
        sources = list_sources(self.root)
        self.assertGreaterEqual(result["seed_sources_added"], 30)
        self.assertEqual(stats(self.root)["asset_count"], 0)
        by_id = {row["id"]: row for row in sources}
        self.assertEqual(by_id["dribbble"]["status"], "restricted")
        self.assertEqual(by_id["egfe-zenodo"]["status"], "quarantined")
        self.assertEqual(by_id["carbon-design-system"]["status"], "link_only")
        self.assertTrue((self.root / "visual-inspiration").is_dir())
        self.assertTrue((self.root / "implementation-references").is_dir())
        self.assertTrue((self.root / "research-datasets").is_dir())

    def test_import_requires_individual_rights_and_search_returns_verified_asset(self):
        with self.assertRaisesRegex(ValueError, "individually verified"):
            import_asset(self.root, self.image, self._metadata(rights_status="unknown"))
        imported = import_asset(self.root, self.image, self._metadata())
        self.assertEqual(imported["status"], "imported")
        self.assertEqual(imported["mime_type"], "image/png")
        self.assertEqual(len(imported["sha256"]), 64)
        result = search(self.root, "editorial magazine typography", category="visual_inspiration", limit=8)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["rights"]["file_license"], "CC-BY-4.0")
        self.assertEqual(result[0]["attributes"]["image_width_px"], 64)
        self.assertEqual(result[0]["attributes"]["image_height_px"], 48)
        self.assertEqual(result[0]["attributes"]["industry"], "publishing")
        self.assertEqual(result[0]["retrieval_evidence"]["vision_analysis"], "not_performed")
        self.assertTrue((self.root / result[0]["asset_path"]).is_file())
        self.assertTrue((self.root / result[0]["thumbnail_path"]).is_file())
        self.assertEqual(stats(self.root)["asset_count"], 1)
        self.assertEqual(len(search(self.root, "editorial", filters={"industry": "publishing"})), 1)
        self.assertEqual(len(search(self.root, "editorial", filters={"component": "article-card"})), 1)

    def test_duplicate_import_is_idempotent_and_near_duplicates_are_reported(self):
        first = import_asset(self.root, self.image, self._metadata())
        second = import_asset(self.root, self.image, self._metadata())
        self.assertEqual(first["asset_id"], second["asset_id"])
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(stats(self.root)["asset_count"], 1)

    def test_implementation_reference_text_is_indexed_and_never_executed(self):
        add_source(self.root, {"id":"licensed-code-fixture", "name":"Licensed code reference", "category":"implementation_reference",
                    "url":"https://example.test/code", "source_license":"per-file review", "rights_status":"per_asset", "status":"link_only"})
        source = Path(self.tmp.name) / "button.css"
        source.write_text(".button-primary { transition: color 160ms; }\n@media (prefers-reduced-motion: reduce) { .button-primary { transition: none; } }\n", encoding="utf-8")
        metadata = {"source_id":"licensed-code-fixture", "title":"Accessible button transition", "description":"Button implementation and reduced motion handling",
                    "license":"MIT", "rights_status":"verified", "attribution":"Example maintainer",
                    "evidence_url":"https://example.test/code/license", "permitted_uses":["local_reference"],
                    "tags":["component:button", "implementation:css"]}
        result = import_asset(self.root, source, metadata)
        self.assertEqual(result["kind"], "code")
        self.assertIsNone(result["thumbnail_path"])
        import sqlite3
        db = sqlite3.connect(self.root / "library.sqlite3")
        db.execute("DROP TABLE asset_fts")
        db.execute("CREATE VIRTUAL TABLE asset_fts USING fts5(asset_id UNINDEXED, title, description, tags, source_name)")
        db.commit(); db.close()
        initialize(self.root, seed=False)
        found = search(self.root, "prefers reduced motion transition none")
        self.assertEqual(len(found), 1)
        self.assertIn("prefers-reduced-motion", found[0]["implementation_excerpt"])
        self.assertIn("never executed", found[0]["execution_policy"])
        self.assertEqual(stats(self.root)["assets_by_kind"], {"code": 1})
        source.write_text("API_KEY = 'this-is-a-very-long-example-secret-value'\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "credential-like"):
            import_asset(self.root, source, {**metadata, "title":"Credential example"})

    def test_query_filter_and_source_diversity_are_enforced(self):
        import_asset(self.root, self.image, self._metadata())
        self.assertEqual(search(self.root, "editorial", filters={"industry": "finance"}), [])
        with self.assertRaisesRegex(ValueError, "non-empty"):
            search(self.root, " ")
        self.assertLessEqual(len(search(self.root, "editorial", limit=100)), 8)

    def test_search_returns_each_assets_own_metadata_after_ranking(self):
        import_asset(self.root, self.image, self._metadata())
        add_source(self.root, {"id": "second-editorial-fixture", "name": "Second editorial fixture",
                    "category": "visual_inspiration", "url": "https://second.example.test/editorial",
                    "source_license": "per-asset review", "rights_status": "per_asset", "status": "link_only"})
        from PIL import Image
        second_image = Path(self.tmp.name) / "second-reference.png"
        Image.new("RGB", (72, 48), "#a15c38").save(second_image)
        second_metadata = self._metadata(
            source_id="second-editorial-fixture", title="Editorial reference collection",
            description="Editorial reference collection with a compact card layout",
            tags=["product:editorial", "style:quiet-grid", "layout:compact-cards", "viewport:mobile"],
            attributes={"product_type": "editorial", "industry": "design tooling", "device_type": "mobile",
                        "visual_style": "quiet-grid", "layout_pattern": "compact-cards",
                        "component_types": ["reference-card"]})
        import_asset(self.root, second_image, second_metadata)
        found = search(self.root, "editorial reference", limit=8)
        by_title = {row["title"]: row["attributes"] for row in found}
        self.assertEqual(by_title["Editorial magazine layout"]["visual_style"], "typography-led")
        self.assertEqual(by_title["Editorial magazine layout"]["device_type"], "desktop")
        self.assertEqual(by_title["Editorial reference collection"]["visual_style"], "quiet-grid")
        self.assertEqual(by_title["Editorial reference collection"]["device_type"], "mobile")

    def test_restricted_sources_cannot_be_queued(self):
        add_source(self.root, {"id":"restricted-source", "name":"Restricted source", "category":"visual_inspiration",
                    "url":"https://restricted.example.test/", "rights_status":"restricted", "status":"restricted"})
        with self.assertRaisesRegex(ValueError, "cannot be queued"):
            queue_source(self.root, "restricted-source", "https://restricted.example.test/sample.png")

    def test_bounded_download_requires_hash_and_records_a_verified_ingestion(self):
        from types import SimpleNamespace
        raw = self.image.read_bytes()
        class Response:
            status = 200
            headers = {"Content-Type": "image/png"}
            def __init__(self, data): self.stream = __import__("io").BytesIO(data)
            def geturl(self): return "https://example.test/reference.png"
            def read(self, size=-1): return self.stream.read(size)
            def close(self): self.stream.close()
            def __enter__(self): return self
            def __exit__(self, *args): self.close()
        opener = SimpleNamespace(open=lambda request, timeout: Response(raw))
        import hashlib
        with patch("fiola.visual_library.build_opener", return_value=opener), \
             patch("fiola.visual_library.socket.getaddrinfo", return_value=[(None,None,None,None,("93.184.216.34",443))]):
            result = download_asset(self.root, "licensed-editorial-fixture", "https://example.test/reference.png",
                                    hashlib.sha256(raw).hexdigest(), self._metadata())
        self.assertEqual(result["download_status"], "complete")
        self.assertEqual(result["downloaded_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(stats(self.root)["asset_count"], 1)
        self.assertEqual(json.loads((self.root / "ingestion-log.jsonl").read_text(encoding="utf-8").splitlines()[0])["event"], "asset_download_verified")

    def test_download_blocks_unapproved_hosts_and_fails_checksum_mismatch(self):
        import hashlib
        from types import SimpleNamespace
        with self.assertRaisesRegex(ValueError, "outside the source's explicitly allowed host list"):
            download_asset(self.root, "licensed-editorial-fixture", "https://evil.invalid/reference.png",
                           "0" * 64, self._metadata(), retries=0)
        raw = self.image.read_bytes()
        class Response:
            status = 200
            headers = {"Content-Type": "image/png"}
            def __init__(self): self.stream = __import__("io").BytesIO(raw)
            def geturl(self): return "https://example.test/reference.png"
            def read(self, size=-1): return self.stream.read(size)
            def close(self): self.stream.close()
            def __enter__(self): return self
            def __exit__(self, *args): self.close()
        with patch("fiola.visual_library.build_opener", return_value=SimpleNamespace(open=lambda request, timeout: Response())), \
             patch("fiola.visual_library.socket.getaddrinfo", return_value=[(None,None,None,None,("93.184.216.34",443))]):
            result = download_asset(self.root, "licensed-editorial-fixture", "https://example.test/reference.png",
                                    "0" * 64, self._metadata(), retries=0)
        self.assertEqual(result["status"], "failed")
        self.assertIn("SHA-256", result["error"])
        self.assertEqual(stats(self.root)["asset_count"], 0)

    def test_mcp_and_context_use_the_same_local_retrieval_surface(self):
        names = {tool["name"] for tool in TOOLS}
        self.assertTrue({"visual_library_search", "visual_library_stats", "visual_library_sources"} <= names)
        import_asset(self.root, self.image, self._metadata())
        with patch.dict(os.environ, {"FIOLA_VISUAL_LIBRARY_DIR": str(self.root)}):
            result = call_tool("visual_library_search", {"query":"editorial magazine typography"})
            mcp_stats = call_tool("visual_library_stats", {})
            from fiola.context import prepare_task_context
            context = prepare_task_context(Path(self.tmp.name), "Design an editorial magazine website", include_memory=False)
            from fiola.design import build_creative_direction_brief
            direction = build_creative_direction_brief("Editorial magazine website with typography")
        self.assertEqual(len(result), 1)
        self.assertEqual(mcp_stats["asset_count"], 1)
        self.assertEqual(len(context["design_knowledge"]["visual_library_references"]), 1)
        self.assertIn("not attached or transmitted automatically", context["design_knowledge"]["visual_library_policy"])
        self.assertEqual(len(direction["rights_verified_visual_references"]), 1)
        self.assertIn("never attached or transmitted", direction["visual_reference_policy"])


if __name__ == "__main__":
    unittest.main()
