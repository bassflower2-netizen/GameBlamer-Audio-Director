import json
from pathlib import Path
import unittest
from audio_director.diagnostics import explain_exception
from audio_director.mcp_client import CALLBACK_PORT, CLIENT_METADATA_URL, validate_client_metadata

class DiagnosticTests(unittest.TestCase):
    def test_nested_exception_shows_leaf(self):
        group = ExceptionGroup("TaskGroup", [ValueError("Dynamic client registration not supported"),
                                             OSError("Connection failed")])
        self.assertEqual(explain_exception(group),
                         ["ValueError: Dynamic client registration not supported", "OSError: Connection failed"])

    def test_redact(self):
        errors = explain_exception(ValueError("http://example.test/a?code=secret bearer TOKEN"))
        self.assertNotIn("secret", errors[0])
        self.assertNotIn("TOKEN", errors[0])

    def test_metadata_matches_client(self):
        doc = json.loads((Path(__file__).resolve().parents[1] / "oauth-client-v3.json").read_text())
        self.assertEqual(doc["client_id"], CLIENT_METADATA_URL)
        self.assertEqual(doc["redirect_uris"], [f"http://127.0.0.1:{CALLBACK_PORT}/callback"])
        self.assertEqual(doc["token_endpoint_auth_method"], "none")

    def test_metadata_content_type(self):
        doc = json.loads((Path(__file__).resolve().parents[1] / "oauth-client-v3.json").read_text())
        validate_client_metadata("application/json; charset=utf-8", doc)
        with self.assertRaisesRegex(ValueError, "incorrect Content-Type"):
            validate_client_metadata("text/plain", doc)
        with self.assertRaisesRegex(ValueError, "incorrect redirect URI"):
            validate_client_metadata("application/json", dict(doc, redirect_uris=["http://127.0.0.1:42/callback"]))
