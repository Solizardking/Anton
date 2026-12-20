import copy
import os
from pathlib import Path
import unittest

from aristotle_solana.crust_agent import GOALS, Lean, SCHEMA, run_goal, replay_proof


class FakeLean:
    version = "Lean (version 4.36.0, fake)"
    def __init__(self):
        self.calls = []
    def check(self, goal, recipe):
        self.calls.append(recipe)
        return {"status": "lean_rejected", "proof_sha256": "fake", "axioms": None}


class AgentTest(unittest.TestCase):
    def test_model_text_never_reaches_lean_or_receipt(self):
        lean = FakeLean()
        malicious = "simp\n#eval IO.Process.spawn {}"
        r = run_goal("debit-conserves", lean, lambda *_: malicious, 2)
        self.assertEqual(len(r["attempts"]), 2)
        self.assertEqual(lean.calls, [])
        self.assertNotIn(malicious, str(r))
        self.assertEqual(r["verdict"], "unresolved")

    def test_retry_receives_failure_and_excludes_used_recipe(self):
        lean, seen = FakeLean(), []
        def model(goal, allowed, feedback):
            seen.append((allowed, feedback))
            return allowed[0]
        r = run_goal("debit-conserves", lean, model, 2)
        self.assertNotIn("simp", seen[1][0])
        self.assertEqual(seen[1][1], "lean_rejected")
        self.assertEqual(r["credits_spent"], 0)
        self.assertEqual(r["remote_escalation"], "disabled")

    def test_corrupt_receipt_is_rejected(self):
        self.assertFalse(replay_proof({"schema": SCHEMA, "scope": "live"}, FakeLean()))

    @unittest.skipUnless(os.getenv("CRUST_TEST_LEAN"), "set CRUST_TEST_LEAN for real Lean checks")
    def test_real_lean_repair_and_negative_controls(self):
        lean=Lean(Path(os.environ["CRUST_TEST_LEAN"]))
        r=run_goal("debit-conserves", lean, budget=2)
        self.assertEqual([x["status"] for x in r["attempts"]], ["lean_rejected","proved"])
        self.assertFalse(r["first_pass"])
        self.assertTrue(replay_proof(r, lean))
        changed=copy.deepcopy(r)
        changed["attempts"][-1]["proof_sha256"]="0"*64
        self.assertFalse(replay_proof(changed,lean))
        invalid=run_goal("invalid-unconditional-debit", lean, budget=2)
        self.assertEqual(invalid["verdict"],"unresolved")
        invalid["verdict"]="proved"
        self.assertFalse(replay_proof(invalid,lean))
