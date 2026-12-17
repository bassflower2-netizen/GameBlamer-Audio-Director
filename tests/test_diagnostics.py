import json
from pathlib import Path
import unittest
from audio_director.diagnostics import explain_exception
from audio_director.mcp_client import CALLBACK_PORT, CLIENT_METADATA_URL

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
        doc = json.loads((Path(__file__).resolve().parents[1] / "oauth-client.json").read_text())
        self.assertEqual(doc["client_id"], CLIENT_METADATA_URL)
        self.assertEqual(doc["redirect_uris"], [f"http://127.0.0.1:{CALLBACK_PORT}/callback"])
        self.assertEqual(doc["token_endpoint_auth_method"], "none")
