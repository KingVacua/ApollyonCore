import unittest

from apollyon.network import admit


class NetworkLaneTests(unittest.TestCase):
    def test_empty_record_is_denied(self):
        result = admit({})
        self.assertEqual(result["decision"], "DENY")
        self.assertFalse(result["socket_opened"])

    def test_unfamiliar_destination_is_denied(self):
        record = {
            "status": "ACCEPTED_DESIGN",
            "purpose": "read",
            "source_identity": "local:engine",
            "destination_identity": "https://example.invalid",
            "direction": "outbound",
            "least_privilege_scope": "read snapshot",
            "expiry_or_review_date": "2026-11-19",
            "owner_approval_ref": "Vacua test",
        }
        result = admit(record)
        self.assertEqual(result["decision"], "DENY")
        self.assertFalse(result["socket_opened"])

    def test_named_local_destination_does_not_open_a_socket(self):
        record = {
            "status": "ACCEPTED_DESIGN",
            "purpose": "export snapshot",
            "source_identity": "local:engine",
            "destination_identity": "local:board",
            "direction": "outbound",
            "least_privilege_scope": "read snapshot",
            "expiry_or_review_date": "2026-11-19",
            "owner_approval_ref": "Vacua test",
        }
        result = admit(record)
        self.assertEqual(result["decision"], "ALLOW_LOCAL_ONLY")
        self.assertFalse(result["socket_opened"])
        self.assertFalse(result["executes"])
