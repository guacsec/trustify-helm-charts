"""Check release ordering and matrix construction without GitHub or Docker.

Run from the repository root: python3 -m unittest discover -s hack/tests
Image resolution is stubbed so the tests also verify that both modes reuse the
resolved image for shared tags and missing release history fails explicitly.
"""

import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "kind_matrix", Path(__file__).resolve().parents[1] / "kind-matrix.py"
)
matrix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matrix)


class MatrixTest(unittest.TestCase):
    def test_semver_order_ignores_newer_backports_and_prereleases(self):
        releases = [{"tag_name": tag} for tag in [
            "v0.6.4", "v0.7.2", "v0.7.1", "v0.4.21", "v0.5.0", "v0.6.3",
            "v0.3.6", "v0.2.19", "v0.1.1", "nightly",
        ]] + [
            {"tag_name": "v0.8.0", "prerelease": True},
            {"tag_name": "v1.0.0", "draft": True},
        ]
        resolved = []

        def resolve(tag):
            resolved.append(tag)
            return f"image-for-{tag}"

        result = matrix.build_matrix(releases, resolve)["include"]
        self.assertEqual(resolved, ["latest", "0.7.z", "0.6.z", "0.4.z", "0.5.z"])
        self.assertEqual([c["tag"] for c in result if c["api_version"] == "v2"], ["0.4.z", "0.4.z"])
        self.assertEqual({c["api_version"] for c in result if c["tag"] != "0.4.z"}, {"v3"})
        self.assertEqual([(c["tag"], c["mode"], c["image"]) for c in result], [
            ("latest", "psql", "image-for-latest"),
            ("0.7.z", "psql", "image-for-0.7.z"),
            ("0.6.z", "psql", "image-for-0.6.z"),
            ("0.4.z", "psql", "image-for-0.4.z"),
            ("latest", "trustd", "image-for-latest"),
            ("0.6.z", "trustd", "image-for-0.6.z"),
            ("0.5.z", "trustd", "image-for-0.5.z"),
            ("0.4.z", "trustd", "image-for-0.4.z"),
        ])

    def test_psql_has_one_case_when_0_4_is_among_the_two_highest_lines(self):
        releases = [{"tag_name": tag} for tag in ["v0.4.21", "v0.5.0"]]
        result = matrix.build_matrix(releases, lambda tag: f"image-for-{tag}")["include"]
        self.assertEqual([c["tag"] for c in result if c["mode"] == "psql"], [
            "latest", "0.5.z", "0.4.z",
        ])

    def test_future_stable_lines_enter_native_matrix_automatically(self):
        releases = [{"tag_name": tag} for tag in ["v0.9.0", "v0.10.0", "v1.0.0", "v0.7.3"]]
        result = matrix.build_matrix(releases, lambda tag: f"image-for-{tag}")["include"]
        self.assertEqual([(c["tag"], c["mode"]) for c in result], [
            ("latest", "psql"),
            ("1.0.z", "psql"),
            ("0.10.z", "psql"),
            ("latest", "trustd"),
            ("1.0.z", "trustd"),
            ("0.10.z", "trustd"),
            ("0.9.z", "trustd"),
        ])

    def test_missing_release_history_fails_instead_of_shrinking_matrix(self):
        with self.assertRaises(ValueError):
            matrix.release_lines([{"tag_name": "v0.7.2"}])


if __name__ == "__main__":
    unittest.main()
