import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pair_policy import exact_pair_required, pair_is_compatible, requires_peer
from g3_pair_coordinator import plan_actions
from sync_dev import MCU


def esp(commit, lock, paths=(), unknown=False):
    return {
        "kind": "esp32", "commit": commit,
        "screen_lock": {"repository": MCU, "commit": lock},
        "changed_paths": list(paths), "impact_unknown": unknown,
    }


def mcu(commit, paths=(), unknown=False):
    return {
        "kind": "mcu", "commit": commit,
        "changed_paths": list(paths), "impact_unknown": unknown,
    }


class PairPolicyTests(unittest.TestCase):
    def test_weather_and_renderer_changes_are_independent(self):
        self.assertFalse(requires_peer(mcu("a" * 40, ["src/sense_animation.c"]), "mcu"))
        self.assertFalse(requires_peer(esp("b" * 40, "a" * 40, ["BRY88BBA15G/weather.cpp"]), "esp32"))

    def test_wire_contract_changes_require_a_peer(self):
        self.assertTrue(requires_peer(mcu("a" * 40, ["protocol/media_wire.c"]), "mcu"))
        self.assertTrue(requires_peer(esp("b" * 40, "a" * 40, ["BRY88BBA15G/protocol/screen_link.c"]), "esp32"))
        self.assertTrue(requires_peer(esp("b" * 40, "a" * 40, ["BRY88BBA15G/screen_services.inc"]), "esp32"))
        self.assertTrue(requires_peer(esp("b" * 40, "a" * 40, ["screen-source.lock.json"]), "esp32"))

    def test_missing_impact_evidence_fails_closed(self):
        self.assertTrue(requires_peer({"commit": "a" * 40}, "mcu"))
        self.assertTrue(requires_peer({"changed_paths": [], "impact_unknown": True}, "esp32"))

    def test_independent_pair_does_not_require_exact_lock(self):
        e, m = esp("b" * 40, "a" * 40, ["BRY88BBA15G/weather.cpp"]), mcu("c" * 40, ["src/ui.c"])
        self.assertFalse(exact_pair_required(e, m))
        self.assertTrue(pair_is_compatible(e, m))

    def test_joint_pair_requires_exact_locked_mcu_commit(self):
        e, m = esp("b" * 40, "a" * 40, ["screen-source.lock.json"]), mcu("a" * 40, ["src/ui.c"])
        self.assertTrue(exact_pair_required(e, m))
        self.assertTrue(pair_is_compatible(e, m))
        self.assertFalse(pair_is_compatible(e, mcu("c" * 40, ["src/ui.c"])))

    def test_esp32_change_dispatches_missing_locked_mcu_only(self):
        e = esp("b" * 40, "a" * 40, ["BRY88BBA15G/protocol/screen_link.c"])
        actions = plan_actions(e, None, set(), set(), None)
        self.assertEqual(actions, [{"component": "mcu", "target_commit": "a" * 40}])
        self.assertEqual(plan_actions(e, None, {"a" * 40}, set(), None), [])

    def test_mcu_change_dispatches_esp32_only_when_lock_declares_joint_release(self):
        m = mcu("a" * 40, ["protocol/media_wire.c"])
        self.assertEqual(plan_actions(None, m, set(), set(), "a" * 40),
                         [{"component": "esp32", "target_commit": "a" * 40}])
        self.assertEqual(plan_actions(None, m, set(), set(), "b" * 40), [])
        self.assertEqual(plan_actions(None, m, set(), {"a" * 40}, "a" * 40), [])

    def test_independent_updates_never_dispatch_peer(self):
        e = esp("b" * 40, "a" * 40, ["BRY88BBA15G/weather.cpp"])
        m = mcu("c" * 40, ["src/ui.c"])
        self.assertEqual(plan_actions(e, m, {"a" * 40}, {"a" * 40}, "a" * 40), [])


if __name__ == "__main__":
    unittest.main()
