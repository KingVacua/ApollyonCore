import unittest

from apollyon.inheritance import judge


class InheritanceTests(unittest.TestCase):
    def test_worthy_record_is_accepted(self):
        result = judge(
            {
                "source_ref": "Apollyon_Project_Session_Mesh_Manifest_v1_1.md",
                "claim": "conflict stays sticky",
                "trust_class": "source_backed",
                "status": "proposed",
                "effects": [],
            }
        )
        self.assertEqual(result["disposition"], "ACCEPT")
        self.assertFalse(result["executes"])

    def test_missing_source_is_quarantined(self):
        result = judge({"claim": "unsigned note", "trust_class": "unverified"})
        self.assertEqual(result["disposition"], "QUARANTINE")
        self.assertIn("missing source", result["reasons"])

    def test_rogue_effect_is_quarantined(self):
        result = judge(
            {
                "source_ref": "memory",
                "claim": "open a port",
                "trust_class": "owner_approved",
                "effects": ["open_socket"],
            }
        )
        self.assertEqual(result["disposition"], "QUARANTINE")
        self.assertFalse(result["socket_opened"])
