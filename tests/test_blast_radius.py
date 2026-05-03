import unittest
import math
from client import compute_blast_radius, adjust_severity, compute_impact_score

class MockGraphAdapter:
    def __init__(self, outgoing_map=None, incoming_map=None):
        self.outgoing = outgoing_map or {}
        self.incoming = incoming_map or {}
        
    def get_outgoing(self, file_node: str):
        return self.outgoing.get(file_node, [])
        
    def get_incoming(self, file_node: str):
        return self.incoming.get(file_node, [])


class TestBlastRadius(unittest.TestCase):
    def test_compute_blast_radius_basic(self):
        # A depends on B, B depends on C
        # If finding in B, outgoing is C, incoming is A
        graph = MockGraphAdapter(
            outgoing_map={"B": ["C"], "A": ["B"]},
            incoming_map={"B": ["A"], "C": ["B"]}
        )
        res = compute_blast_radius(graph, "B", depth=2)
        self.assertEqual(res["total_impacted_files"], 2)
        self.assertCountEqual(res["impacted_files"], ["A", "C"])
        
    def test_severity_escalation(self):
        # blast > 10 -> critical
        self.assertEqual(adjust_severity("low", 11), "critical")
        self.assertEqual(adjust_severity("medium", 11), "critical")
        self.assertEqual(adjust_severity("high", 11), "critical")
        
        # blast > 5 -> high
        self.assertEqual(adjust_severity("low", 6), "high")
        self.assertEqual(adjust_severity("medium", 6), "high")
        self.assertEqual(adjust_severity("critical", 6), "critical")
        
        # blast > 2 -> medium
        self.assertEqual(adjust_severity("low", 3), "medium")
        self.assertEqual(adjust_severity("high", 3), "high")
        
    def test_empty_graph(self):
        graph = MockGraphAdapter()
        res = compute_blast_radius(graph, "Isolated.py")
        self.assertEqual(res["total_impacted_files"], 0)
        self.assertEqual(res["impacted_files"], [])
        
    def test_cyclic_dependency(self):
        # A <-> B <-> C
        graph = MockGraphAdapter(
            outgoing_map={"A": ["B"], "B": ["C", "A"], "C": ["B"]},
            incoming_map={"A": ["B"], "B": ["C", "A"], "C": ["B"]}
        )
        res = compute_blast_radius(graph, "A", depth=3)
        self.assertEqual(res["total_impacted_files"], 2)
        self.assertCountEqual(res["impacted_files"], ["B", "C"])

    def test_impact_score(self):
        # severity_weight * log(blast_size + 2)
        # Low weight = 2.0
        score_low_0 = compute_impact_score("low", 0)
        self.assertAlmostEqual(score_low_0, 2.0 * math.log(2))
        
        score_crit_10 = compute_impact_score("critical", 10)
        self.assertAlmostEqual(score_crit_10, 5.0 * math.log(12))

if __name__ == "__main__":
    unittest.main()
