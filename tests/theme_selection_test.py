"""Theme selection and substitution through the real recipe evaluator."""
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [os.environ["CLOD_CHECKOUT"], str(ROOT / "authoring")]
from clod import recipe
import recipe_world

LOOKS = {'night': 'theme', 'contrast-night': 'theme-high-contrast', 'daylight': 'theme-daylight', 'noir': 'theme-noir', 'ivory': 'theme-ivory', 'sage': 'theme-sage'}

class ThemeSelection(unittest.TestCase):
    def test_each_look_selects_one_provider_without_application_look_settings(self):
        world = recipe_world.world()
        for look, slug in LOOKS.items():
            with self.subTest(look=look):
                result = recipe.evaluate(world, {"targets": ["web", "ios", "android", "macos", "windows", "tvos"],
                    "server": "own-hardware", "video": False, "look": look, "cardBack": "plain"})
                self.assertTrue(result["ok"], result)
                design = result["design"]
                component = next(value for value in design["components"] if value["id"] == "theme")
                self.assertEqual(component["name"], "pkg:clod/com.clodhub/" + slug)
                self.assertNotIn("themeName", component["configuration"])
                self.assertNotIn("look", design["configuration"])
                self.assertEqual(design["configuration"]["cardBack"], "plain")
                self.assertIn("animated-background", {value["id"] for value in design["components"]})
                links = design["design"]["connections"]
                self.assertTrue(any(link["source"]["instance"] == "theme"
                    and link["target"]["instance"] == "animated-background" for link in links))

    def test_explicit_provider_substitution_takes_precedence_over_the_look_answer(self):
        world = recipe_world.world()
        provider = json.loads((Path(os.environ["OURPOKER_COMPONENTS"]) / "theme-sage/component.json").read_text())
        world = recipe.World(world.recipe, world.application, world.packages,
            {"theme": (provider["identity"]["name"], provider["identity"]["version"])}, world.authority)
        result = recipe.evaluate(world, {"targets": ["web"], "server": "own-hardware", "video": False, "look": "night"})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["design"]["selections"]["theme"]["component"], provider["identity"]["name"])
        self.assertEqual(result["design"]["selections"]["theme"]["reason"], "substituted")

if __name__ == "__main__":
    unittest.main()
