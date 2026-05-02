import json
import unittest

from review_core import analyze_python_code, analyze_python_code_json


class ReviewCoreTests(unittest.TestCase):
    def test_detects_division_by_zero_and_scores_payload(self) -> None:
        payload = analyze_python_code(
            """
            def divide(value):
                return value / 0
            """,
            file_path="example.py",
        )

        codes = {finding["code"] for finding in payload["findings"]}

        self.assertIn("division-by-zero", codes)
        self.assertLess(payload["summary"]["overall_score"], 100)
        self.assertEqual(payload["file"], "example.py")
        self.assertIn("Code Review Report", payload["report"])

    def test_json_output_is_valid_and_includes_category_scores(self) -> None:
        raw = analyze_python_code_json(
            """
            import os

            def run(command):
                return os.system(command)
            """
        )
        payload = json.loads(raw)

        self.assertIn("scores", payload)
        self.assertIn("security", payload["scores"])
        self.assertIn("findings", payload)


if __name__ == "__main__":
    unittest.main()
