"""Tests of this recipe under clod's evaluator (clod.recipe), which implements the recipe evaluation rules.

They check the evaluator against what the rules say, for each answer set in recipe.json, for every answer that changes which
components are included or which hosts are selected, and for each error code. The point is to show the written rules are
complete: nothing here assembles, installs or runs an application.

Run from the repository root with clod on PYTHONPATH: python3 -B tests/evaluate_recipe_test.py
"""
import os
import copy
import itertools
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "authoring"))
sys.path.insert(0, os.environ.get("CLOD_CHECKOUT", str(ROOT.parent.parent / "clod")))  # CLOD_CHECKOUT, else the sibling checkout

import draw_design  # noqa: E402
from clod import recipe as E  # noqa: E402
import recipe_world  # noqa: E402
from clod import application as clod_application  # noqa: E402
from clod.diagram import generate as diagram  # noqa: E402

WORLD = recipe_world.world()
RECIPE = WORLD.recipe
SETS = {s["id"]: s["answers"] for s in RECIPE["tests"]["answerSets"]}
SETS = {"default": RECIPE["tests"]["defaultAnswers"], **SETS}
INVITATION = "https://ourapps.app/l/0123456789abcdef01234567"
KEY, SECRET = {"secretRef": "ourpoker/video-key"}, {"secretRef": "ourpoker/video-secret"}
# The release pipeline's references are plain reference names (its release.json renders them); unset is none.
STORE, ANDROID, WEB_DEPLOY = "ourpoker-store-credentials", "ourpoker-android-signing", "ourpoker-web-deploy"
# The default answers with builds published: every signing and deployment reference is asked.
PUBLISHED = {**SETS["default"], "publish": True, "videoKey": "ourpoker/video-key", "videoSecret": "ourpoker/video-secret",
             "storeCredentials": STORE, "androidSigning": ANDROID, "webDeploy": WEB_DEPLOY}

CONDITIONAL = {"web-host", "apple-host", "android-host", "windows-desktop", "guided-tour", "video-calls", "store-update", "ourapps-release"}
# turn-engine's computer-players requirement is optional (0.3.0), so computer-players and poker-strategy follow the answer.
assert any(p["type"] == "com.clodhub/computer-players" and p.get("optional") for p in WORLD.manifests["turn-engine"]["requires"])


def evaluated(answers, world=WORLD):
    result = E.evaluate(world, answers)
    assert result["ok"], result
    return result["design"]


def settings_of(design):
    out = {c["id"]: c["configuration"] for c in design["components"]}
    out["application"] = design["configuration"]
    return out


def ids_of(design):
    return {c["id"] for c in design["components"]}


def codes(result):
    assert not result["ok"], "expected an error"
    return {(e["code"], e["path"]) for e in result["errors"]}


# What each answer set must give, from the rules: which conditional components are out, the settings the answers (and the
# fixed configuration, and the selected host) decide, and the selections.
EXPECTED = {
    "default": dict(
        out={"store-update", "ourapps-release"},
        settings={
            "web-host": {"webAddress": "http://localhost:5173"},
            "apple-host": {"targets": "web ios android macos windows tvos", "bundleIdentifier": "app.ourapps.ourpoker"},
            "android-host": {"packageId": "app.ourapps.ourpoker"},
            "server-host": {"provider": "cloudflare-free", "accountReference": "ourpoker-cloudflare-account", "allowedOrigins": "http://localhost:5173", "roomPrefix": "ourpoker-"},
            "video-calls": {"keyReference": None, "secretReference": None},
            "card-graphics": {"backStyle": "stripes"}, "translations": {"languages": "en fr de es"},
            "seating": {"maximumPlayers": 9}, "holdem-rules": {"seats": 9}, "chip-ledger": {"seats": 9}, "room-directory": {"roomCapacity": 9},
            "tournament": {"startingStack": 5000, "rebuyStack": 5000, "rebuysPerPlayer": 1}, "level-schedule": {"levelSeconds": 600},
            "game-clock": {"decisionSeconds": 30}, "turn-engine": {"decisionSeconds": 30}, "computer-players": {"mode": "on-request"},
            "invitations": {"inviteAddress": "http://localhost:5173"},
            "application": {"webAddress": "http://localhost:5173", "packageId": "app.ourapps.ourpoker", "updatesEnabled": False, "computerPlayers": "on-request", "maximumPlayers": 9},
        },
        selections={"server": "cloudflare-free", "realtime": "free", "video": "free"}),
    "book-club": dict(
        out={"web-host", "windows-desktop", "store-update", "video-calls"},
        settings={
            "apple-host": {"targets": "ios android tvos"}, "ourapps-release": {"targets": "ios android tvos", "androidSigning": ANDROID, "storeCredentials": STORE},
            "translations": {"languages": "en fr"}, "tournament": {"startingStack": 3000, "rebuyStack": 3000},
            "server-host": {"provider": "cloudflare-free", "accountReference": "ourpoker-cloudflare-account"},
        },
        selections={"server": "cloudflare-free", "realtime": "free"}),
    "poker-league": dict(
        out=set(),
        settings={
            "store-update": {"inviteAddress": INVITATION, "enabled": True}, "application": {"updatesEnabled": True, "inviteAddress": INVITATION, "webAddress": "https://poker.acme.io"},
            "web-host": {"webAddress": "https://poker.acme.io"}, "server-host": {"allowedOrigins": "https://poker.acme.io", "provider": "cloudflare-free"},
            "invitations": {"inviteAddress": "https://poker.acme.io"},
        },
        selections={"server": "cloudflare-free", "realtime": "free", "video": "free"}),
    "company-event": dict(
        out={"ourapps-release"},
        settings={"server-host": {"provider": "own-hardware", "accountReference": "none"}, "store-update": {"inviteAddress": INVITATION}},
        selections={"server": "own-hardware", "realtime": "own-hardware", "video": "paid"}),
    "company-event-hosted": dict(
        out=set(),
        settings={"server-host": {"provider": "cloudflare-paid", "accountReference": "ourpoker-cloudflare-account"}},
        selections={"server": "cloudflare-paid", "realtime": "paid", "video": "paid"}),
    "tv-only": dict(
        out={"web-host", "android-host", "windows-desktop", "store-update", "video-calls", "guided-tour", "ourapps-release"},
        settings={"apple-host": {"targets": "tvos"}, "translations": {"languages": "en"}},
        selections={"server": "cloudflare-free", "realtime": "free"}),
    "browser-only-no-extras": dict(
        out={"apple-host", "android-host", "windows-desktop", "store-update", "video-calls", "guided-tour", "ourapps-release"},
        settings={"tournament": {"rebuysPerPlayer": 0}, "application": {"computerPlayers": "none", "rebuysPerPlayer": 0}},
        selections={"server": "cloudflare-free", "realtime": "free"}),
    "large-paid-host": dict(
        out={"store-update"},
        settings={
            "card-graphics": {"backStyle": "plain"}, "seating": {"maximumPlayers": 6}, "chip-ledger": {"seats": 6}, "holdem-rules": {"seats": 6},
            "tournament": {"rebuysPerPlayer": 3}, "computer-players": {"mode": "fill-empty"}, "video-calls": {"serviceUrl": "https://video.acme.io"},
            "apple-host": {"bundleIdentifier": "io.acme.poker"}, "android-host": {"packageId": "io.acme.poker"},
            "ourapps-release": {"bundleIdentifier": "io.acme.poker", "androidSigning": ANDROID, "webDeploy": WEB_DEPLOY, "storeCredentials": STORE,
                                "hostingAccount": "ourpoker-cloudflare-account", "storeAddress": "https://ourapps.app"},
            "application": {"packageId": "io.acme.poker", "maximumPlayers": 6, "computerPlayers": "fill-empty"},
            "server-host": {"provider": "cloudflare-paid"},
        },
        selections={"server": "cloudflare-paid", "realtime": "paid", "video": "paid"}),
    "clinic": dict(
        out={"apple-host", "android-host", "store-update", "video-calls", "guided-tour", "ourapps-release"},
        settings={
            "web-host": {"webAddress": "https://clinic.example"}, "server-host": {"provider": "own-hardware", "accountReference": "none", "allowedOrigins": "https://clinic.example"},
            "translations": {"languages": "en es"},
        },
        selections={"server": "own-hardware", "realtime": "own-hardware"}),
    "no-computers": dict(
        out={"apple-host", "windows-desktop", "store-update", "ourapps-release"},
        settings={"application": {"computerPlayers": "none"}},
        selections={"server": "cloudflare-free", "realtime": "free", "video": "free"}),
}
# The dry run's answers: nothing but devices, size, language, video and server; no reference is asked.
EXPECTED["local-web"] = dict(
    out={"apple-host", "android-host", "windows-desktop", "store-update", "video-calls", "ourapps-release"},
    settings={"server-host": {"provider": "own-hardware", "accountReference": "none"}, "translations": {"languages": "en"},
              "application": {"inviteAddress": "http://localhost:5173", "serverAddress": "http://localhost:8788"}},
    selections={"server": "own-hardware", "realtime": "own-hardware"})
EXPECTED["fill-empty-own-hardware"] = dict(
    out={"apple-host", "android-host", "windows-desktop", "store-update", "video-calls", "guided-tour", "ourapps-release"},
    settings={"computer-players": {"mode": "fill-empty"}, "application": {"computerPlayers": "fill-empty", "maximumPlayers": 8, "cardBack": "stripes"},
              "seating": {"maximumPlayers": 8}, "server-host": {"provider": "own-hardware"}},
    selections={"server": "own-hardware", "realtime": "own-hardware"})
# The light-look dry run selects ivory and independently requests plain card backs.
EXPECTED["ivory-web-ios"] = dict(
    out={"android-host", "windows-desktop", "store-update", "video-calls", "ourapps-release"},
    settings={"card-graphics": {"backStyle": "plain"}, "application": {"cardBack": "plain", "computerPlayers": "fill-empty", "maximumPlayers": 8},
              "apple-host": {"targets": "web ios"}, "translations": {"languages": "en fr"}},
    selections={"server": "own-hardware", "realtime": "own-hardware"})
EXPECTED["web-own-hardware"] = dict(
    out={"apple-host", "android-host", "windows-desktop", "store-update", "video-calls", "guided-tour", "ourapps-release"},
    settings={"server-host": {"provider": "own-hardware", "accountReference": "none"}, "translations": {"languages": "en fr"},
              "application": {"computerPlayers": "none", "serverAddress": "http://localhost:8788"}},
    selections={"server": "own-hardware", "realtime": "own-hardware"})
# Phones and television with video and updates but no lessons: guided-tour's native files are replaced by stand-ins.
EXPECTED["native-no-lessons"] = dict(
    out={"web-host", "windows-desktop", "guided-tour", "ourapps-release"},
    settings={"apple-host": {"targets": "ios android tvos"}, "translations": {"languages": "en fr"}, "application": {"languages": "en fr", "updatesEnabled": True},
              "store-update": {"inviteAddress": INVITATION}},
    selections={"server": "cloudflare-free", "realtime": "free", "video": "free"})
# Windows alone keeps the web project (web-host), which the Windows build packs; the deployed server address is an answer.
EXPECTED["windows-only"] = dict(
    out={"apple-host", "android-host", "store-update", "video-calls", "ourapps-release"},
    settings={"web-host": {"webAddress": "http://localhost:5173"}, "server-host": {"provider": "own-hardware"},
              "application": {"serverAddress": "https://poker.clinic.example"}},
    selections={"server": "own-hardware", "realtime": "own-hardware"})
for name in ("browser-only-no-extras", "no-computers", "web-own-hardware"):
    EXPECTED[name]["out"] |= {"computer-players", "poker-strategy"}


for expectation in EXPECTED.values():
    expectation["selections"]["theme"] = "any"


def required_but_unconnected(design):
    """Every non-optional requirement of every included instance, from the manifests, against the design's connections."""
    connected = {(c["target"]["instance"], c["target"]["port"]): 0 for c in design["design"]["connections"]}
    for c in design["design"]["connections"]:
        connected[(c["target"]["instance"], c["target"]["port"])] += 1
    present = ["application"] + [c["id"] for c in design["components"]]
    missing = []
    for instance in present:
        for port in WORLD.manifests[instance]["requires"]:
            if not port.get("optional") and connected.get((instance, port["id"])) != 1:
                missing.append(f"{instance}.{port['id']}")
    return missing


class AnswerSets(unittest.TestCase):
    def test_the_expected_table_covers_every_answer_set(self):
        self.assertEqual(sorted(EXPECTED), sorted(SETS))
        self.assertGreaterEqual(len(RECIPE["tests"]["answerSets"]), 9)

    def test_each_answer_set_gives_the_design_the_rules_say(self):
        for name, answers in SETS.items():
            with self.subTest(name):
                design = evaluated(answers)
                want = EXPECTED[name]
                every = {c["id"] for c in RECIPE["components"]}
                self.assertEqual(ids_of(design), every - want["out"], "included components")
                self.assertTrue(want["out"] <= CONDITIONAL | {"computer-players", "poker-strategy"})
                settings = settings_of(design)
                for instance, values in want["settings"].items():
                    for setting, value in values.items():
                        self.assertEqual(settings[instance].get(setting), value, f"{instance}.{setting}")
                self.assertEqual({k: v["profile"] for k, v in design["selections"].items()}, want["selections"])
                for job, selection in design["selections"].items():
                    self.assertTrue(selection["reason"] and selection["component"].startswith("pkg:clod/com.clodhub/"), job)

    def test_unasked_references_stay_unset_and_defaults_apply(self):
        book = settings_of(evaluated(SETS["book-club"]))
        self.assertEqual(book["ourapps-release"]["webDeploy"], "none", "web is not a target: webDeploy is not asked and keeps its default")
        self.assertNotIn("keyReference", book.get("video-calls", {}))
        own = settings_of(evaluated(SETS["company-event"]))
        self.assertEqual(own["server-host"]["accountReference"], "none", "own hardware: the account reference keeps its default")
        self.assertNotIn("hostingAccount", evaluated(SETS["company-event"])["answers"])

    def test_every_setting_exists_with_the_right_type_and_every_required_one_has_a_value(self):
        for name, answers in SETS.items():
            with self.subTest(name):
                design = evaluated(answers)
                for component in design["components"]:
                    manifest = WORLD.manifests[component["id"]]
                    declared = {s["id"] for s in manifest["collect"]}
                    self.assertLessEqual(set(component["configuration"]), declared, component["id"])
                    # clod's own check: grammar, type, secret shape, required settings, address host and port
                    effective = clod_application.configuration(manifest["collect"], component["configuration"])
                    self.assertEqual(effective, component["configuration"], component["id"])
                own = clod_application.configuration(WORLD.manifests["application"]["collect"], design["configuration"])
                self.assertEqual(own, design["configuration"])

    def test_no_secret_value_and_no_null_anywhere_in_the_design(self):
        text = json.dumps(evaluated(SETS["default"]))
        self.assertNotIn("null", text)
        for component in evaluated(SETS["default"])["components"]:
            for setting in WORLD.manifests[component["id"]]["collect"]:
                if setting["secret"] and setting["id"] in component["configuration"]:
                    self.assertEqual(list(component["configuration"][setting["id"]]), ["secretRef"])

    def test_every_non_optional_requirement_is_connected_once(self):
        for name, answers in SETS.items():
            with self.subTest(name):
                self.assertEqual(required_but_unconnected(evaluated(answers)), [])

    def test_connections_only_join_included_instances(self):
        for name, answers in SETS.items():
            with self.subTest(name):
                design = evaluated(answers)
                present = {"application"} | ids_of(design)
                for c in design["design"]["connections"]:
                    self.assertIn(c["source"]["instance"], present)
                    self.assertIn(c["target"]["instance"], present)
                recipe_count = sum(1 for c in RECIPE["connections"] if c["source"]["instance"] in present and c["target"]["instance"] in present)
                self.assertEqual(len(design["design"]["connections"]), recipe_count)

    def test_output_bytes_are_identical_across_evaluations(self):
        for name, answers in SETS.items():
            with self.subTest(name):
                first = E.to_json(E.evaluate(WORLD, answers))
                second = E.to_json(E.evaluate(recipe_world.world(), copy.deepcopy(answers)))
                self.assertEqual(first, second)
                shuffled = dict(reversed(list(answers.items())))
                self.assertEqual(first, E.to_json(E.evaluate(WORLD, shuffled)), "answer order does not matter")
                self.assertEqual(first, E.to_json(json.loads(first)), "canonical form is stable")

    def test_the_design_is_an_clod_definition_with_answers_and_selections(self):
        """clod's own validation (the one `resolve`, `install` and `update` run on a definition file) accepts every design as emitted."""
        for name, answers in SETS.items():
            with self.subTest(name):
                design = evaluated(answers)
                self.assertEqual(design["recipe"], {"name": RECIPE["name"], "version": RECIPE["version"]})
                self.assertEqual(set(design["answers"]) - {q["id"] for q in RECIPE["questions"]}, set())
                self.assertTrue(design["answers"] and design["selections"])
                validated = clod_application.validate_definition(json.loads(E.to_json(design)))
                self.assertEqual(validated, design)
                self.assertIn("answers", validated)
                self.assertIn("selections", validated)

    def test_clod_refuses_a_definition_whose_answers_or_selections_are_not_maps(self):
        design = evaluated(SETS["default"])
        for field in ("answers", "selections"):
            with self.subTest(field), self.assertRaises(Exception):
                clod_application.validate_definition({**design, field: ["not", "a", "map"]})
        with self.assertRaises(Exception):
            clod_application.validate_definition({**design, "unknown": 1})

    def test_the_recorded_answers_are_the_asked_ones(self):
        design = evaluated(SETS["book-club"])
        self.assertEqual(design["answers"]["targets"], ["ios", "android", "tvos"], "option order")
        self.assertNotIn("webDeploy", design["answers"], "web is not a target: not asked")
        self.assertNotIn("videoKey", design["answers"], "video is off: not asked")
        self.assertEqual(design["selections"]["server"]["profile"], "cloudflare-free")

    def test_validate_design_accepts_every_drawing(self):
        for name, answers in SETS.items():
            with self.subTest(name):
                drawing = draw_design.drawing(evaluated(answers))
                diagram.validate_design(copy.deepcopy(drawing))

    def test_one_source_for_numbers_the_rules_file_states(self):
        rules = json.loads((ROOT / "rules" / "texas-holdem-house-rules.json").read_text())
        for name, answers in SETS.items():
            with self.subTest(name):
                s = settings_of(evaluated(answers))
                players, chips = answers.get("players", 9), answers.get("startingChips", 5000)
                for target in (s["seating"]["maximumPlayers"], s["holdem-rules"]["seats"], s["chip-ledger"]["seats"], s["room-directory"]["roomCapacity"], s["application"]["maximumPlayers"]):
                    self.assertEqual(target, players)
                self.assertEqual([s["tournament"]["startingStack"], s["tournament"]["rebuyStack"], s["application"]["startingStack"]], [chips] * 3)
                self.assertEqual(s["chip-ledger"]["startingStack"], 5000, "the ledger's own startingStack is not set: the tournament issues the chips")
                self.assertEqual(s["application"]["levelSeconds"], s["level-schedule"]["levelSeconds"])
                self.assertEqual(s["application"]["decisionSeconds"], s["game-clock"]["decisionSeconds"])
        default = settings_of(evaluated(SETS["default"]))
        self.assertEqual([default["seating"]["maximumPlayers"], default["tournament"]["startingStack"], default["level-schedule"]["levelSeconds"]],
                         [rules["players"]["maximum"], rules["chips"]["starting_stack"], rules["blinds"]["level_duration_seconds"]])


REFERENCES = {"videoKey": "ourpoker/video-key", "videoSecret": "ourpoker/video-secret", "hostingAccount": "ourpoker-cloudflare-account",
              "storeCredentials": STORE, "androidSigning": ANDROID, "webDeploy": WEB_DEPLOY}
TARGETS = RECIPE["questions"][0]["options"]
TARGET_SETS = [list(c) for size in range(1, len(TARGETS) + 1) for c in itertools.combinations(TARGETS, size)]  # none is invalid
# Every question named by a component's includedWhen or a question's askWhen, with its values; targets takes every non-empty set.
CONDITION_VALUES = {"targets": TARGET_SETS, "video": [True, False], "publish": [True, False], "releases": [True, False],
                    "updates": [True, False], "computerPlayers": ["none", "on-request", "fill-empty"], "server": ["cloudflare", "own-hardware"],
                    "lessons": [True, False], "look": ['night', 'contrast-night', 'daylight', 'noir', 'ivory', 'sage']}
# The questions that decide which components are included and which hosts are selected, apart from targets.
DECIDING = ["video", "publish", "releases", "updates", "computerPlayers", "server"]


def every_combination():
    """Every inclusion-and-scale combination plus one binding per look."""
    for targets in TARGET_SETS:
        for values in itertools.product(*(CONDITION_VALUES[key] for key in DECIDING + ["lessons"]), ("small", "medium", "large")):
            yield {**REFERENCES, "targets": targets, **dict(zip(DECIDING + ["lessons"], values)), "scale": values[-1]}
    for look in CONDITION_VALUES["look"]:
        yield {**REFERENCES, **SETS["default"], "look": look}


def target_classes():
    """One target set per way targets can decide inclusion (web, windows, any Apple device, android): the first set in
    TARGET_SETS order with that membership, 15 in all."""
    chosen = {}
    for targets in TARGET_SETS:
        t = set(targets)
        chosen.setdefault(("web" in t, "windows" in t, bool(t & {"ios", "macos", "tvos"}), "android" in t), targets)
    return list(chosen.values())


def pairwise_rows():
    """Every original condition pair, plus every look against each target set and condition value."""
    others = [key for key in CONDITION_VALUES if key not in ("targets", "look")]
    for index, targets in enumerate(TARGET_SETS):
        for turn in range(3):
            row = {"targets": targets}
            for position, key in enumerate(others):
                values = CONDITION_VALUES[key]
                row[key] = values[(turn + (index >> position)) % len(values)]
            yield row
    for index, targets in enumerate(TARGET_SETS):
        for look_index, look in enumerate(CONDITION_VALUES["look"]):
            yield {"targets": targets, "look": look, **{
                key: CONDITION_VALUES[key][(index + look_index) % len(CONDITION_VALUES[key])]
                for key in others}}


def single_values():
    """Every value of every other question at least once on the default answers: each choice, each language alone and all of
    them, integer bounds, and each text and secret reference value the recipe's answer sets use."""
    seen = {}
    for answers in SETS.values():
        for key, value in answers.items():
            seen.setdefault(key, [])
            if value not in seen[key]:
                seen[key].append(value)
    for question in RECIPE["questions"]:
        key = question["id"]
        if key in CONDITION_VALUES:
            continue
        if question["type"] == "choice":
            values = question["options"]
        elif question["type"] == "set":
            values = [[option] for option in question["options"]] + [question["options"]]
        elif question["type"] == "integer":
            values = [question["min"], question["max"]]
        else:
            values = seen.get(key, [])
        for value in values:
            yield {**SETS["default"], key: value}


def cases():
    """The answer sets EveryAnswer evaluates, in a fixed order with no repeats: every combination of DECIDING with each of
    target_classes(), pairwise_rows() and single_values(), on the default answers and the secret references, with every
    condition question answered."""
    defaults = {q["id"]: q["default"] for q in RECIPE["questions"] if q["id"] in CONDITION_VALUES and "default" in q}
    base = {**defaults, **SETS["default"], **REFERENCES}
    out, keys = [], set()
    rows = [{"targets": t, **dict(zip(DECIDING, values)), "lessons": True}
            for t in target_classes() for values in itertools.product(*(CONDITION_VALUES[k] for k in DECIDING))]
    for row in rows + list(pairwise_rows()) + list(single_values()):
        answers = {**base, **row}
        key = json.dumps(answers, sort_keys=True)
        if key not in keys:
            keys.add(key)
            out.append(answers)
    return out


CASES = cases()
RESULTS = {}


def evaluate_case(answers):
    key = json.dumps(answers, sort_keys=True)
    if key not in RESULTS:
        RESULTS[key] = E.evaluate(WORLD, answers)
    return RESULTS[key]


class EveryAnswer(unittest.TestCase):
    """Runs every generated case through the evaluator, covering all inclusion combinations,
    every pair of condition-question values, every look with every target set, and scalar boundaries."""

    def test_the_cases_cover_what_the_docstring_says(self):
        def condition_names(text):
            return {key for key in CONDITION_VALUES if re.search(r"\b" + key + r"\b", text)}
        named = set().union(*(condition_names(c["includedWhen"]) for c in RECIPE["components"] if c.get("includedWhen")),
                            *(condition_names(q["askWhen"]) for q in RECIPE["questions"] if q.get("askWhen")),
                            *(condition_names(c["includedWhen"]) for job in RECIPE["jobs"]
                              for c in job["candidates"] if c.get("includedWhen")))
        self.assertEqual(named, set(CONDITION_VALUES))
        self.assertEqual(len(target_classes()), 15)
        self.assertEqual(len(CASES), 1992)
        decided = {tuple(json.dumps(case.get(k)) for k in ["targets"] + DECIDING) for case in CASES}
        for targets in target_classes():
            for values in itertools.product(*(CONDITION_VALUES[k] for k in DECIDING)):
                self.assertIn(tuple(json.dumps(v) for v in [targets, *values]), decided)
        for first, second in itertools.combinations(CONDITION_VALUES, 2):
            met = {(json.dumps(case.get(first)), json.dumps(case.get(second))) for case in CASES}
            for a, b in itertools.product(CONDITION_VALUES[first], CONDITION_VALUES[second]):
                self.assertIn((json.dumps(a), json.dumps(b)), met, (first, second))
        for question in RECIPE["questions"]:
            values = {json.dumps(case.get(question["id"])) for case in CASES}
            expected = {"choice": lambda q: q["options"], "integer": lambda q: [q["min"], q["max"]], "boolean": lambda q: [True, False],
                        "set": lambda q: [[o] for o in q["options"]]}.get(question["type"], lambda q: [])(question)
            for value in expected:
                self.assertIn(json.dumps(value), values, question["id"])

    def test_every_non_optional_requirement_is_connectable_for_every_case(self):
        bad, evaluated_cases = [], 0
        for answers in CASES:
            result = E.evaluate(WORLD, answers)
            RESULTS[json.dumps(answers, sort_keys=True)] = result
            evaluated_cases += 1
            if not result["ok"]:
                bad.append((answers["targets"], answers["video"], answers["computerPlayers"], result["errors"][:2]))
            elif required_but_unconnected(result["design"]):
                bad.append((answers, required_but_unconnected(result["design"])))
        self.assertEqual(bad[:3], [])
        self.assertEqual(evaluated_cases, len(CASES), "every case through clod.recipe.evaluate")

    def test_inclusion_follows_the_conditions_for_every_case(self):
        for answers in CASES:
            result = evaluate_case(answers)
            self.assertTrue(result["ok"], result.get("errors"))
            present = ids_of(result["design"])
            t = set(answers["targets"])
            self.assertEqual("web-host" in present, bool(t & {"web", "windows"}))
            self.assertEqual("apple-host" in present, bool(t & {"ios", "macos", "tvos"}))
            self.assertEqual("android-host" in present, "android" in t)
            self.assertEqual("windows-desktop" in present, "windows" in t)
            self.assertEqual("video-calls" in present, answers["video"])
            self.assertEqual("guided-tour" in present, answers["lessons"])
            self.assertEqual("store-update" in present, answers["updates"])
            self.assertEqual("ourapps-release" in present, answers["publish"] or answers["releases"])
            self.assertEqual("computer-players" in present, answers["computerPlayers"] != "none")
            self.assertEqual("poker-strategy" in present, answers["computerPlayers"] != "none")


class Selection(unittest.TestCase):
    def test_the_scale_picks_the_cheapest_fitting_candidate_and_the_server_answer_restricts_them(self):
        def pick(scale, server):
            return {k: v["profile"] for k, v in evaluated({**SETS["default"], "scale": scale, "server": server})["selections"].items() if k != "theme"}
        self.assertEqual(pick("small", "cloudflare"), {"server": "cloudflare-free", "realtime": "free", "video": "free"})
        self.assertEqual(pick("medium", "cloudflare"), {"server": "cloudflare-free", "realtime": "free", "video": "free"})
        self.assertEqual(pick("large", "cloudflare"), {"server": "cloudflare-paid", "realtime": "paid", "video": "paid"})
        self.assertEqual(pick("small", "own-hardware"), {"server": "own-hardware", "realtime": "own-hardware", "video": "free"})
        self.assertEqual(pick("large", "own-hardware"), {"server": "own-hardware", "realtime": "own-hardware", "video": "paid"})

    def test_without_an_override_question_the_cheapest_candidate_wins_whatever_the_provider(self):
        recipe = copy.deepcopy(RECIPE)
        for job in recipe["jobs"]:
            job.pop("overrideQuestion", None)
        design = evaluated({**SETS["default"], "scale": "large"}, WORLD.with_recipe(recipe))
        self.assertEqual(design["selections"]["server"]["profile"], "own-hardware", "cost none ranks below metered")

    def test_a_job_with_no_fitting_candidate_is_uncovered(self):
        recipe = copy.deepcopy(RECIPE)
        recipe["jobs"][0]["candidates"] = [c for c in recipe["jobs"][0]["candidates"] if c["profile"] == "cloudflare-free"]
        self.assertIn(("uncovered", "server"), codes(E.evaluate(WORLD.with_recipe(recipe), {**SETS["default"], "scale": "large"})))
        self.assertTrue(E.evaluate(WORLD.with_recipe(recipe), SETS["default"])["ok"])

    def test_a_job_whose_component_is_left_out_selects_nothing(self):
        self.assertNotIn("video", evaluated(SETS["book-club"])["selections"])
        self.assertIn("video", evaluated(SETS["default"])["selections"])


class Rules(unittest.TestCase):
    """Each error code, and each `sets` form, with small changes to the recipe or the answers."""

    def mutate(self, change):
        recipe = copy.deepcopy(RECIPE)
        change(recipe)
        return WORLD.with_recipe(recipe)

    def question(self, recipe, qid):
        return next(q for q in recipe["questions"] if q["id"] == qid)

    def test_unanswered(self):
        answers = {k: v for k, v in PUBLISHED.items() if k not in ("server", "storeCredentials")}
        self.assertEqual(codes(E.evaluate(WORLD, answers)), {("unanswered", "answers.server"), ("unanswered", "answers.storeCredentials")})

    def test_invalid_answers(self):
        base = PUBLISHED
        for change, path in (({"players": 10}, "answers.players"), ({"players": True}, "answers.players"), ({"targets": ["web", "fax"]}, "answers.targets"), ({"targets": []}, "answers.targets"),
                             ({"look": "neon"}, "answers.look"), ({"video": "yes"}, "answers.video"), ({"videoKey": "bad key!"}, "answers.videoKey"),
                             ({"hostingAccount": "Bad_Name"}, "answers.hostingAccount"), ({"webAddress": "not an address"}, "answers.webAddress"),
                             ({"bundleId": "NoDots"}, "answers.bundleId"), ({"nonsense": 1}, "answers.nonsense")):
            with self.subTest(change):
                self.assertIn(("invalid-answer", path), codes(E.evaluate(WORLD, {**base, **change})))

    def test_ask_when_false_takes_the_default_and_ignores_a_supplied_answer(self):
        design = evaluated({**SETS["default"], "video": False, "videoKey": "ourpoker/video-key", "videoServiceUrl": "https://video.acme.io"})
        self.assertNotIn("videoKey", design["answers"])
        self.assertNotIn("video-calls", ids_of(design))
        self.assertEqual(design["answers"]["video"], False)
        # a question that is asked but unanswered takes its default; an asked reference without an answer is an error
        asked = evaluated({k: v for k, v in SETS["default"].items() if k != "webAddress"})
        self.assertEqual(settings_of(asked)["web-host"]["webAddress"], "http://localhost:5173")
        self.assertIn(("unanswered", "answers.videoKey"), codes(E.evaluate(WORLD, {k: v for k, v in PUBLISHED.items() if k != "videoKey"})))

    def test_conditions(self):
        def with_condition(condition):
            def change(recipe):
                next(c for c in recipe["components"] if c["id"] == "store-update")["includedWhen"] = condition
            return ids_of(evaluated(SETS["default"], self.mutate(change)))
        self.assertIn("store-update", with_condition("scale == 'small'"))
        self.assertNotIn("store-update", with_condition("scale == 'large'"))
        self.assertIn("store-update", with_condition("scale in ['small', 'large']"))
        self.assertIn("store-update", with_condition("'tvos' in targets"))
        self.assertIn("store-update", with_condition("video"))
        self.assertNotIn("store-update", with_condition("updates"))
        self.assertIn("store-update", with_condition("!updates"))
        self.assertIn("store-update", with_condition("video && lessons"))
        self.assertNotIn("store-update", with_condition("video && updates"))
        self.assertIn("store-update", with_condition("updates || video"))
        self.assertIn("store-update", with_condition("players >= 9 && size(languages) == 4"))
        self.assertNotIn("store-update", with_condition("hostingAccount == ''"), "an asked reference has its value")
        self.assertIn("store-update", with_condition("storeInvitation == ''"), "an unasked text question has its default")

    def test_settings_precedence_collect_default_then_configuration_then_question(self):
        default = settings_of(evaluated(SETS["default"]))
        self.assertEqual(WORLD.manifests["chip-ledger"]["collect"][4], {"id": "seats", "type": "integer", "grammar": "integer", "required": False, "secret": False, "default": 9})
        self.assertEqual(default["chip-ledger"]["minimumUnit"], 1, "collect default")
        self.assertEqual(default["computer-players"]["thinkMinMs"], 300, "recipe configuration")
        self.assertEqual(settings_of(evaluated({**SETS["default"], "players": 4}))["chip-ledger"]["seats"], 4, "question over the default")

        def change(recipe):
            next(c for c in recipe["components"] if c["id"] == "seating")["configuration"]["maximumPlayers"] = 5
        world = self.mutate(change)
        self.assertEqual(settings_of(evaluated(SETS["default"], world))["seating"]["maximumPlayers"], 9, "question over the recipe's configuration")

    def test_a_set_on_an_excluded_component_is_ignored(self):
        design = evaluated({**SETS["default"], "targets": ["web"]})
        self.assertNotIn("apple-host", ids_of(design))
        self.assertEqual(design["configuration"]["packageId"], "app.ourapps.ourpoker")

    def test_sets_forms_literal_answer_map_from_scale_template_and_ref(self):
        def change(recipe):
            q = self.question(recipe, "look")
            q["effects"].append({"sets": {
                "room-directory.maxConnections": {"fromScale": "concurrentPeople"},
                "server-host.roomPrefix": {"template": "{{answer}}-room-"},
                "card-graphics.cardWidth": 60,
                "card-graphics.cornerStyle": "square",
                "application.signingEnvironmentPrefix": {"map": {"night": "NIGHT", "ivory": "IVORY"}},
            }})
        world = self.mutate(change)
        small = settings_of(evaluated(PUBLISHED, world))
        self.assertEqual([small["room-directory"]["maxConnections"], small["server-host"]["roomPrefix"], small["card-graphics"]["cardWidth"], small["card-graphics"]["cornerStyle"]], [10, "night-room-", 60, "square"])
        self.assertEqual(settings_of(evaluated({**SETS["default"], "scale": "large", "look": "ivory"}, world))["room-directory"]["maxConnections"], 1000)
        self.assertEqual(small["application"]["signingEnvironmentPrefix"], "NIGHT", "map")
        self.assertEqual(small["video-calls"]["keyReference"], KEY, "ref to a secret setting is wrapped")
        self.assertEqual(small["server-host"]["accountReference"], "ourpoker-cloudflare-account", "ref to a plain setting is the name")
        self.assertEqual(settings_of(evaluated(SETS["default"]))["apple-host"]["targets"], "web ios android macos windows tvos", "a set becomes a space-separated string")

    def test_a_template_that_breaks_the_grammar_is_an_invalid_answer(self):
        def change(recipe):
            self.question(recipe, "look")["effects"].append({"sets": {"server-host.roomPrefix": {"template": "{{answer}}!"}}})
        self.assertIn(("invalid-answer", "answers.look"), codes(E.evaluate(self.mutate(change), SETS["default"])))

    def test_an_empty_text_answer_writes_nothing(self):
        design = evaluated({**SETS["default"], "bundleId": ""})
        self.assertEqual(settings_of(design)["apple-host"]["bundleIdentifier"], "app.ourapps.ourpoker", "the recipe's derived value stands")
        self.assertNotIn("serviceUrl", settings_of(design)["video-calls"])
        design = evaluated({**SETS["default"], "bundleId": "io.acme.poker"})
        self.assertEqual(settings_of(design)["apple-host"]["bundleIdentifier"], "io.acme.poker")

    def test_a_required_setting_with_no_value_is_missing(self):
        self.assertIn(("missing-setting", "web-host.webAddress"), codes(E.evaluate(WORLD, {**SETS["default"], "webAddress": ""})))

        def change(recipe):
            next(c for c in recipe["components"] if c["id"] == "web-host")["configuration"].pop("applicationName")
        self.assertIn(("missing-setting", "web-host.applicationName"), codes(E.evaluate(self.mutate(change), SETS["default"])))

    def test_unknown_component_and_unknown_setting(self):
        def component(recipe):
            recipe["components"].append({"id": "ghost", "class": {"provides": [], "requires": [], "configuration": {"type": "object"}}, "preferred": {"name": "pkg:clod/com.clodhub/ghost", "version": "0.1.0"}, "configuration": {}, "includedWhen": None})
        self.assertIn(("unknown-component", "ghost"), codes(E.evaluate(self.mutate(component), SETS["default"])))

        def setting(recipe):
            self.question(recipe, "look")["effects"].append({"sets": {"theme.nonsense": "$answer"}})
        self.assertIn(("unknown-setting", "theme.nonsense"), codes(E.evaluate(self.mutate(setting), SETS["default"])))

        def configuration(recipe):
            next(c for c in recipe["components"] if c["id"] == "theme")["configuration"]["nonsense"] = "x"
        self.assertIn(("unknown-setting", "theme.nonsense"), codes(E.evaluate(self.mutate(configuration), SETS["default"])))

    def test_conflicting_sets(self):
        def change(recipe):
            self.question(recipe, "look")["effects"].append({"sets": {"theme.primaryColour": "gold"}})
            self.question(recipe, "scale")["effects"].append({"sets": {"theme.primaryColour": "blue"}})
        self.assertIn(("conflicting-sets", "theme.primaryColour"), codes(E.evaluate(self.mutate(change), SETS["default"])))

        def exclusive(recipe):
            self.question(recipe, "look")["effects"].append({"sets": {"theme.primaryColour": "gold"}})
            q = self.question(recipe, "updates")
            q["effects"].append({"sets": {"theme.primaryColour": "blue"}})
        # both asked here as well: still a conflict; the recipe validator is what rejects non-exclusive questions beforehand
        self.assertIn(("conflicting-sets", "theme.primaryColour"), codes(E.evaluate(self.mutate(exclusive), SETS["default"])))

    def test_an_asked_question_beats_an_unasked_one_that_sets_the_same_target(self):
        def change(recipe):
            self.question(recipe, "bundleId")["effects"] = []
            self.question(recipe, "videoServiceUrl")["effects"] = [{"sets": {"video-calls.serviceUrl": "$answer"}}]
            alternative = {"id": "videoServiceUrl2", "ask": "x", "askWhen": "!video", "type": "text", "default": "https://fallback.acme.io",
                           "effects": [{"sets": {"video-calls.serviceUrl": "$answer"}}]}
            recipe["questions"].append(alternative)
        design = evaluated({**SETS["default"], "videoServiceUrl": "https://video.acme.io"}, self.mutate(change))
        self.assertEqual(settings_of(design)["video-calls"]["serviceUrl"], "https://video.acme.io")

    def test_unconnected_when_a_connection_is_missing_or_doubled(self):
        def missing(recipe):
            recipe["connections"] = [c for c in recipe["connections"] if not (c["target"] == {"instance": "seating", "port": "guest-identity"})]
        self.assertIn(("unconnected", "seating.guest-identity"), codes(E.evaluate(self.mutate(missing), SETS["default"])))

        def doubled(recipe):
            recipe["connections"].append(copy.deepcopy(next(c for c in recipe["connections"] if c["target"]["instance"] == "seating")))
        self.assertIn(("unconnected", "seating.guest-identity"), codes(E.evaluate(self.mutate(doubled), SETS["default"])))

    def test_a_connection_to_an_excluded_component_is_dropped_and_an_optional_requirement_may_stay_open(self):
        design = evaluated(SETS["tv-only"])
        self.assertFalse([c for c in design["design"]["connections"] if "web-host" in (c["source"]["instance"], c["target"]["instance"])])
        open_ports = {f"{c['id']}.{p['id']}" for c in design["components"] for p in WORLD.manifests[c["id"]]["requires"] if p.get("optional")}
        self.assertTrue({"display-mode.display-mode-configuration"} <= open_ports)
        self.assertFalse([c for c in design["design"]["connections"] if c["target"] == {"instance": "display-mode", "port": "display-mode-configuration"}])

    def test_the_application_is_an_instance_of_the_design(self):
        design = evaluated(SETS["default"])
        targets = {(c["target"]["instance"], c["target"]["port"]) for c in design["design"]["connections"]}
        for port in WORLD.manifests["application"]["requires"]:
            if not port.get("optional"):
                self.assertIn(("application", port["id"]), targets)
        self.assertIn(("realtime-rooms", "game-adapter"), targets)
        source = [c["source"] for c in design["design"]["connections"] if c["target"] == {"instance": "realtime-rooms", "port": "game-adapter"}]
        self.assertEqual(source, [{"instance": "application", "port": "game-adapter"}])

    def test_computer_players_and_poker_strategy_are_left_out_for_none_and_nothing_is_left_unconnected(self):
        none = evaluated({**SETS["default"], "computerPlayers": "none"})
        self.assertFalse({"computer-players", "poker-strategy"} & ids_of(none))
        self.assertIn("poker-odds", ids_of(none))
        self.assertEqual(required_but_unconnected(none), [])
        self.assertFalse([c for c in none["design"]["connections"] if "computer-players" in (c["source"]["instance"], c["target"]["instance"])])
        open_ports = {f"{c['id']}.{p['id']}" for c in none["components"] for p in WORLD.manifests[c["id"]]["requires"] if p.get("optional")}
        self.assertIn("turn-engine.computer-players", open_ports)
        self.assertTrue({"computer-players", "poker-strategy"} <= ids_of(evaluated({**SETS["default"], "computerPlayers": "fill-empty"})))

    def test_store_credentials_are_asked_only_when_published_for_updates_or_an_iphone_target(self):
        def release(**changes):
            return evaluated({**PUBLISHED, **changes})
        web_only = release(targets=["web"])
        self.assertNotIn("storeCredentials", web_only["answers"])
        self.assertEqual(settings_of(web_only)["ourapps-release"]["storeCredentials"], "none")
        self.assertEqual(settings_of(release(targets=["web"], updates=True, storeInvitation=INVITATION))["ourapps-release"]["storeCredentials"], STORE)
        self.assertEqual(settings_of(release(targets=["ios"]))["ourapps-release"]["storeCredentials"], STORE)
        self.assertEqual(settings_of(release(targets=["android", "macos", "tvos"]))["ourapps-release"]["storeCredentials"], "none")
        self.assertIn(("unanswered", "answers.storeCredentials"), codes(E.evaluate(WORLD, {k: v for k, v in PUBLISHED.items() if k != "storeCredentials"})))

    def test_a_local_design_asks_for_no_signing_or_deployment_reference(self):
        local = evaluated({"targets": ["web", "ios", "android"], "server": "own-hardware", "video": True, "updates": True})
        for question in ("webDeploy", "androidSigning", "storeCredentials", "videoKey", "videoSecret", "hostingAccount"):
            self.assertNotIn(question, local["answers"])
        self.assertNotIn("ourapps-release", settings_of(local), "not published and no releases answer: no release pipeline")
        released = settings_of(evaluated({"targets": ["web", "ios", "android"], "server": "own-hardware", "video": True, "updates": True, "releases": True}))
        self.assertEqual({k: v for k, v in released["ourapps-release"].items() if k in ("storeCredentials", "androidSigning", "webDeploy", "hostingAccount")},
                         dict.fromkeys(("storeCredentials", "androidSigning", "webDeploy", "hostingAccount"), "none"))
        self.assertNotIn("keyReference", settings_of(local)["video-calls"])
        # a Cloudflare server needs its account reference whether or not builds are published
        self.assertEqual(codes(E.evaluate(WORLD, {"targets": ["web"], "server": "cloudflare"})), {("unanswered", "answers.hostingAccount")})

    def test_the_devices_answer_goes_to_apple_host_whole(self):
        self.assertEqual(settings_of(evaluated({**SETS["default"], "targets": ["macos", "android", "web"]}))["apple-host"]["targets"], "web android macos")
        self.assertEqual(settings_of(evaluated(SETS["tv-only"]))["apple-host"]["targets"], "tvos")


HELPER = ROOT / "authoring" / "cel_evaluate.mjs"
KINDS = E.question_kinds(RECIPE)
# Expressions over the recipe's questions that use every allowed construct; compared with @bufbuild/cel like the recipe's own
# conditions.
SAMPLES = [
    "true", "false || video", "!lessons", "!!updates", "players >= 6", "players < 4 || startingChips > 3000", "-1 < rebuys",
    "levelSeconds <= 0x258", "rebuys > --1", "rebuys >= -- -1", "-0x1 < rebuys", "decisionSeconds != 30", "size(targets) == 1", "targets.size() > 2", "size(bundleId) > 0",
    "scale in ['medium', 'large']", "scale < 'medium'", "look != 'night'", "!(video && lessons)", "bundleId == ''",
    "'en' in languages && !('de' in languages)", "computerPlayers == 'fill-empty' || (updates && server == 'own-hardware')",
    "webAddress == 'http://localhost:5173'", 'storeInvitation != ""', "r'own-hardware' == server", "'''cloudflare''' == server",
    "players in [2, 6, 9]", "video in [true]", "(players > 2) == (rebuys > 0)", "hostingAccount >= 'o'", r"'\x61\u0062' < look",
    r"size('caf\u00e9') == 4 && webAddress > 'http'", "storeCredentials == '' && videoKey != ''",
]


def conditions_of(recipe):
    out = [c["includedWhen"] for c in recipe["components"] if c.get("includedWhen") is not None]
    out += [q["askWhen"] for q in recipe["questions"] if q.get("askWhen") is not None]
    out += [c["includedWhen"] for j in recipe.get("jobs", []) for c in j["candidates"] if c.get("includedWhen") is not None]
    return sorted(set(out))


def bufbuild(lines):
    """@bufbuild/cel's results for each {kinds, bindings, expressions} line (authoring/cel_evaluate.mjs)."""
    assert (ROOT / "authoring" / "node_modules" / "@bufbuild" / "cel").is_dir(), "run: npm install --prefix authoring"
    done = subprocess.run(["node", str(HELPER)], input="".join(json.dumps(line) + "\n" for line in lines), capture_output=True, text=True, check=True, cwd=ROOT)
    return [json.loads(line)["results"] for line in done.stdout.splitlines()]


class CelParity(unittest.TestCase):
    """Every condition of recipe.json and every sample, for every answer set in recipe.json and every combination
    every_combination() generates: this evaluator and @bufbuild/cel give the same true or false."""

    def test_the_python_evaluator_and_bufbuild_cel_agree(self):
        conditions = conditions_of(RECIPE)
        self.assertEqual(len(conditions), 21, "distinct conditions of the recipe")
        expressions = conditions + SAMPLES
        answer_sets = list(SETS.values()) + list(every_combination())
        lines = [{"kinds": KINDS, "bindings": E.bindings(WORLD, answers), "expressions": expressions} for answers in answer_sets]
        theirs = bufbuild(lines)
        self.assertEqual(len(theirs), len(lines))
        compared, differ = 0, []
        for line, results in zip(lines, theirs):
            for expression, result in zip(line["expressions"], results):
                self.assertIs(type(result), bool, f"{expression}: {result}")
                ours = E.evaluate_condition(expression, line["bindings"], KINDS)
                compared += 1
                if ours != result:
                    differ.append((expression, line["bindings"], ours, result))
        self.assertEqual(differ[:3], [])
        self.assertEqual(compared, (len(SETS) + 63 * 2 * 2 * 2 * 2 * 3 * 2 * 2 * 3 + len(CONDITION_VALUES["look"])) * len(expressions))

    def test_each_condition_takes_both_values_over_the_combinations(self):
        lines = [E.bindings(WORLD, answers) for answers in every_combination()]
        for condition in conditions_of(RECIPE):
            with self.subTest(condition):
                self.assertEqual({E.evaluate_condition(condition, b, KINDS) for b in lines}, {True, False})


class Cel(unittest.TestCase):
    """The parser and type check accept exactly the allowed subset."""

    def holds(self, expression, **answers):
        return E.evaluate_condition(expression, E.bindings(WORLD, {**SETS["default"], **answers}), KINDS)

    def test_the_recipe_conditions_read_the_answers(self):
        apple = "'ios' in targets || 'macos' in targets || 'tvos' in targets"
        self.assertTrue(self.holds(apple))
        self.assertFalse(self.holds(apple, targets=["web", "android"]))
        self.assertTrue(self.holds("computerPlayers != 'none'"))
        self.assertFalse(self.holds("computerPlayers != 'none'", computerPlayers="none"))
        self.assertTrue(self.holds("updates || 'ios' in targets", updates=False))
        self.assertTrue(self.holds("storeCredentials == ''", targets=["web"]), "an unasked reference is the empty text")
        self.assertEqual(E.names_in(E.parse_condition("updates || 'ios' in targets")), {"updates", "targets"})

    def test_literals_and_operators(self):
        self.assertEqual(E.parse_condition("x == -3"), ("call", "==", [("id", "x"), ("lit", -3)]))
        self.assertEqual(E.parse_condition("x in [1, 2,]"), ("call", "in", [("id", "x"), ("list", [("lit", 1), ("lit", 2)])]))
        self.assertEqual(E.parse_condition("!!x"), ("id", "x"))
        self.assertEqual(E.parse_condition("x == --3"), ("call", "==", [("id", "x"), ("lit", 3)]))
        self.assertEqual(E.parse_condition("x == -- -3"), ("call", "==", [("id", "x"), ("lit", -3)]))
        self.assertEqual(E.parse_condition("a || b && c"), ("call", "||", [("id", "a"), ("call", "&&", [("id", "b"), ("id", "c")])]))
        self.assertEqual(E.parse_condition("x // a comment\n == 'a'"), ("call", "==", [("id", "x"), ("lit", "a")]))
        self.assertEqual(E.parse_condition(r"x == '\x41\101\u0042\U00000043\?\`\n'")[2][1], ("lit", "AABC?`\n"))
        self.assertEqual(E.parse_condition(r"x == r'\n'")[2][1], ("lit", "\\n"))
        self.assertEqual(E.parse_condition('x == """a\nb"""')[2][1], ("lit", "a\nb"))

    def test_constructs_outside_the_subset_are_refused(self):
        for expression, why in (("players + 1 > 2", "+ is not allowed"), ("- players < 0", "unary minus"), ("-(3) < players", "unary minus"),
                                ("- 3 < players", "unary minus"), ("---3 < players", "unary minus"), ("- -3 < players", "unary minus"), ("lessons ? true : false", "?:"), ("targets[0] == 'web'", "indexing"),
                                ("targets.all(t, t == 'web')", "the method all()"), ("has(scale.x)", "field selection"), ("scale.x == 'a'", "field selection"),
                                ("{'a': true}", "map or message literal"), ("scale.startsWith('s')", "the method startsWith()"),
                                ("int(scale) == 1", "the function int()"), ("exists(x)", "macros"), ("players == 1.5", "double literal"),
                                ("players == 1u", "uint64 literal"), ("scale == null", "null literal"), ("look == b'a'", "bytes literal"),
                                ("'a\nb' == look", "cannot read"), ("video &&", "unexpected"), ("in == 1", "reserved word"),
                                ("size() == 0", "the function size()"), ("size(look, look) == 0", "the function size()"), ("", "1 to 1000 characters")):
            with self.subTest(expression), self.assertRaises(E.CelError) as caught:
                E.kind_of(E.parse_condition(expression), KINDS)
            self.assertIn(why, str(caught.exception))

    def test_types_are_checked_to_bool(self):
        for expression, why in (("players", "not true or false"), ("lessons == 'yes'", "compares bool with string"), ("players == '5'", "compares int with string"),
                                ("targets == ['web']", "cannot compare sets"), ("lessons < true", "cannot order"), ("'web' in scale", "in needs a value and a list"),
                                ("1 in targets", "not int in list(string)"), ("lessons && players", "&& takes true or false"), ("size(lessons) > 0", "size() takes"),
                                ("ghost", "not a question"), ("scale in []", "1 to 50 values"), ("scale in [look]", "only literals"), ("players in [1, 'a']", "one type"),
                                ("players < 9223372036854775808", "64-bit")):
            with self.subTest(expression), self.assertRaises(E.CelError) as caught:
                E.evaluate_condition(expression, E.bindings(WORLD, SETS["default"]), KINDS)
            self.assertIn(why, str(caught.exception))


class Grammars(unittest.TestCase):
    def test_the_evaluators_grammars_are_clods(self):
        self.assertEqual(E.GRAMMARS, clod_application.GRAMMARS)

    def test_the_diagram_generator_rejects_a_drawing_with_an_unconnected_required_input(self):
        drawing = draw_design.drawing(evaluated(SETS["default"]))
        drawing["connections"] = [c for c in drawing["connections"] if c["target"] != {"instance": "seating", "port": "guest-identity"}]
        with self.assertRaises(diagram.DesignError):
            diagram.validate_design(drawing)


if __name__ == "__main__":
    unittest.main(verbosity=1)
