import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sync_dev import choose, MCU
from pair_policy import pair_is_joint


def esp(run, sha, lock, paths=(), unknown=False):
    return {
        "tag_name": "g3-dev-esp32-" + sha,
        "draft": False,
        "prerelease": True,
        "meta": {
            "kind": "esp32", "run_id": run, "commit": sha,
            "screen_lock": {"repository": MCU, "commit": lock},
            "changed_paths": list(paths), "impact_unknown": unknown,
        },
    }


def mcu(run, sha, paths=(), unknown=False):
    return {
        "tag_name": "g3-dev-mcu-" + sha,
        "draft": False,
        "prerelease": True,
        "meta": {
            "kind": "mcu", "run_id": run, "commit": sha,
            "changed_paths": list(paths), "impact_unknown": unknown,
        },
    }


def load(repo, kind, release):
    return release["meta"]


class PairTests(unittest.TestCase):
    def test_independent_components_can_publish_without_exact_commit_lock(self):
        e = esp(22, "b" * 40, "a" * 40, ["BRY88BBA15G/weather.cpp"])
        m = mcu(23, "c" * 40, ["src/sense_animation.c"])
        pair = choose([e], [m], load)
        self.assertEqual(pair[0]["commit"], "b" * 40)
        self.assertEqual(pair[2]["commit"], "c" * 40)

    def test_joint_esp32_change_requires_exact_locked_mcu_commit(self):
        a, b = "a" * 40, "b" * 40
        e = esp(22, "e" * 40, a, ["BRY88BBA15G/protocol/screen_link.c"])
        wrong = mcu(24, b, ["src/sense_animation.c"])
        right = mcu(21, a, ["src/sense_animation.c"])
        pair = choose([e], [wrong, right], load)
        self.assertEqual(pair[2]["commit"], a)

    def test_joint_mcu_change_requires_exact_esp32_lock(self):
        a, b = "a" * 40, "b" * 40
        old = esp(18, "e" * 40, b, ["BRY88BBA15G/weather.cpp"])
        new = mcu(25, a, ["protocol/media_wire.c"])
        self.assertIsNone(choose([old], [new], load))

    def test_no_pair_when_all_joint_candidates_mismatch(self):
        a, b = "a" * 40, "b" * 40
        e = esp(22, "e" * 40, a, ["screen-source.lock.json"])
        m = mcu(23, b, ["protocol/media_wire.c"])
        self.assertIsNone(choose([e], [m], load))

    def test_legacy_metadata_without_impact_evidence_fails_closed(self):
        a, b = "a" * 40, "b" * 40
        e = esp(22, "e" * 40, a, unknown=True)
        m = mcu(23, b, ["src/ui.c"])
        self.assertIsNone(choose([e], [m], load))

    def test_newest_safe_independent_pair_is_selected(self):
        a, b, c, d = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)
        releases_esp = [
            esp(20, a, a, ["BRY88BBA15G/weather.cpp"]),
            esp(22, b, a, ["BRY88BBA15G/weather.cpp"]),
        ]
        releases_mcu = [
            mcu(19, c, ["src/ui.c"]),
            mcu(23, d, ["src/sense_animation.c"]),
        ]
        pair = choose(releases_esp, releases_mcu, load)
        self.assertEqual(pair[0]["commit"], b)
        self.assertEqual(pair[2]["commit"], d)

    def test_invalid_lock_repository_is_rejected(self):
        e = esp(1, "a" * 40, "a" * 40, ["src/ui.c"])
        e["meta"]["screen_lock"]["repository"] = "someone/else"
        m = mcu(1, "a" * 40, ["src/ui.c"])
        with self.assertRaisesRegex(ValueError, "invalid paired lock"):
            choose([e], [m], load)


    def test_legacy_published_esp_can_pair_with_independent_new_mcu(self):
        e = esp(22, "b" * 40, "a" * 40, unknown=True)
        m = mcu(23, "c" * 40, ["src/sense_animation.c"])
        baseline = {"esp32_commit": "b" * 40, "mcu_commit": "a" * 40}
        pair = choose([e], [m], load, trusted_pair=baseline)
        self.assertIsNotNone(pair)
        self.assertFalse(pair_is_joint(pair[0], pair[2], baseline))

    def test_legacy_published_mcu_can_pair_with_independent_new_esp(self):
        e = esp(23, "b" * 40, "a" * 40, ["BRY88BBA15G/weather.cpp"])
        m = mcu(22, "a" * 40, unknown=True)
        baseline = {"esp32_commit": "old-esp", "mcu_commit": "a" * 40}
        pair = choose([e], [m], load, trusted_pair=baseline)
        self.assertIsNotNone(pair)
        self.assertFalse(pair_is_joint(pair[0], pair[2], baseline))

    def test_legacy_baseline_does_not_allow_a_joint_mcu_change(self):
        e = esp(22, "b" * 40, "a" * 40, unknown=True)
        m = mcu(23, "c" * 40, ["protocol/media_wire.c"])
        baseline = {"esp32_commit": "b" * 40, "mcu_commit": "a" * 40}
        self.assertIsNone(choose([e], [m], load, trusted_pair=baseline))


if __name__ == "__main__":
    unittest.main()
