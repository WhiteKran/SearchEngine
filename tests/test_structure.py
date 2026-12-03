"""Tests for folder/filename structure indexing and catalog listing."""

import tempfile
import unittest
from pathlib import Path

from lore.agent import run_agent
from lore.explorer import Explorer
from lore.structure import cite_location, matching_catalog_roots, structural_lines
from lore.terms import terms


class StructureTests(unittest.TestCase):
    def test_structural_lines_include_file_and_folders(self):
        rows = structural_lines("Races/Gods/Alive/Solaris.md")
        self.assertEqual(rows[0], (-1, "Solaris"))
        self.assertIn((-102, "Alive"), rows)

    def test_cite_location(self):
        self.assertIn("filename", cite_location("a/b.md", -1))
        self.assertIn("line 3", cite_location("a.md", 3))

    def test_count_rocky_planets_nested_folder(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        rocky = (
            root
            / "Locations"
            / "Celestial Bodies"
            / "Planets"
            / "Inhospitable"
            / "Rocky Planets"
        )
        if not rocky.is_dir():
            self.skipTest("sample rocky planets folder not present")
        payload = run_agent(
            "how many Rocky Planets are there",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        self.assertEqual(payload["answer_mode"], "compiled")
        names = {row["passage"] for row in payload["results"]}
        self.assertEqual(names, {"Adonis", "Blau", "Heinale", "Uther", "Wrac"})
        self.assertIn("5", payload["answer"])
        self.assertNotIn("solar system", payload["answer"].lower())

    def test_count_hospitable_planets(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        if not (root / "Locations" / "Celestial Bodies" / "Planets" / "Hospitable").is_dir():
            self.skipTest("missing hospitable folder")
        payload = run_agent(
            "How many hospitable planets are there",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        self.assertEqual({row["passage"] for row in payload["results"]}, {"Astea", "Umbris", "Nesmist"})

    def test_count_planes_expands_inner_and_outer_groups(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        if not (root / "Locations" / "Planes").is_dir():
            self.skipTest("missing planes folder")
        payload = run_agent(
            "How many planes are there?",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        self.assertEqual(payload["answer_mode"], "compiled")
        names = {row["passage"] for row in payload["results"]}
        # Leaf planes / seas, not the Inner/Outer/Lower/Upper group hubs.
        self.assertIn("Astral Plane", names)
        self.assertIn("Material Plane", names)
        self.assertIn("Elemental Plane of Fire", names)
        self.assertIn("Limbo", names)
        self.assertIn("The Abyss", names)
        self.assertIn("Seven Heavens", names)
        self.assertIn("The Nine Hells", names)
        self.assertNotIn("Inner Planes", names)
        self.assertNotIn("Outer Planes", names)
        self.assertNotIn("Lower Planes", names)
        self.assertNotIn("Upper Planes", names)
        self.assertNotIn("Cities", names)
        self.assertNotIn("Avernus", names)  # hell layer, not its own plane
        self.assertGreaterEqual(len(names), 20)
        self.assertNotIn("at least", payload["answer"].lower())

    def test_god_names_not_town_names_folder(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        if not (root / "Races" / "Gods").is_dir():
            self.skipTest("missing gods")
        payload = run_agent(
            "What are the names of the gods? Living, Dead and Fake.",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        text = payload["answer"].lower()
        self.assertIn("solaris", text)
        self.assertIn("rachelis", text)
        self.assertNotIn("airedale", text)
        self.assertGreaterEqual(len(payload["results"]), 14)

    def test_names_of_pcs_excludes_town_names(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        if not (
            root
            / "Locations"
            / "Celestial Bodies"
            / "Planets"
            / "Hospitable"
            / "Astea"
            / "Continents"
            / "Falyimoar"
            / "Burgdalin"
            / "PCs"
        ).is_dir():
            self.skipTest("missing PCs folder")
        payload = run_agent(
            "What are the names of the PCs",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        names = {row["passage"] for row in payload["results"]}
        self.assertIn("Schmebulock", names)
        self.assertIn("Elliott Jhaihiy", names)
        self.assertNotIn("Airedale", names)
        self.assertNotIn("Moressley", names)
        self.assertTrue(all(" (" not in name for name in names))

    def test_count_pcs_includes_nested_my_pcs(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        pcs = (
            root
            / "Locations"
            / "Celestial Bodies"
            / "Planets"
            / "Hospitable"
            / "Astea"
            / "Continents"
            / "Falyimoar"
            / "Burgdalin"
            / "PCs"
        )
        if not pcs.is_dir():
            self.skipTest("missing PCs folder")
        payload = run_agent(
            "How many PCs are there",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        names = {row["passage"] for row in payload["results"]}
        self.assertIn("Elliott Jhaihiy", names)
        self.assertIn("Schmebulock", names)
        self.assertNotIn("My Pcs", names)
        self.assertEqual(len(names), 11)

    def test_count_diseases_skips_overview_note(self):
        root = Path(__file__).resolve().parents[1] / "sample"
        diseases = (
            root
            / "Locations"
            / "Celestial Bodies"
            / "Planets"
            / "Hospitable"
            / "Astea"
            / "Continents"
            / "Falyimoar"
            / "Burgdalin"
            / "Diseases"
        )
        if not diseases.is_dir():
            self.skipTest("missing diseases folder")
        payload = run_agent(
            "How many diseases are there?",
            corpus=root,
            map_path=Path(tempfile.mkdtemp()) / "map.json",
            rebuild=True,
            model=None,
        )
        names = {row["passage"] for row in payload["results"]}
        self.assertNotIn("Diseases of Falyimoar", names)
        self.assertIn("Cackle Fever", names)
        self.assertIn("Wirdholz", names)
        self.assertEqual(len(names), 11)


if __name__ == "__main__":
    unittest.main()
