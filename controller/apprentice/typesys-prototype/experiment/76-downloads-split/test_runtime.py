import contextlib
import io
import json
from pathlib import Path
import re
import runpy
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
m = runpy.run_path(str(HERE / "step.py"))
Frame, Refused, Runner = m["Frame"], m["Refused"], m["Runner"]


def context(prompt):
    return json.JSONDecoder().raw_decode(prompt.split("var $1: received\n", 1)[1])[0]["context"]


def level(prompt):
    return int(re.search(r"^Next free level: \$(\d+)", prompt, re.M)[1])


def delegate(n, which=1, tool=1, budget=24, goal=None):
    return f"${n} := {goal or f'$1.context.parts[{which}]'}\n${n+1} := $1.tools[{tool}]\nfinal: delegate: ${n} ${n+1} check-in {budget}"


def act(n):
    return f"${n} := $1.tools[1].name\n${n+1} := $1.context.goal\nfinal: act: ${n} ${n+1}"


def finish(n, address=None):
    return f"${n} := {address or f'${n-1}.evidence'}\n${n+1} := $1.context.goal\nfinal: return: done ${n} ${n+1} ${n}"


SPEC = {"context": {"goal": "ROOT", "parts": ["CHILD_A", "CHILD_B"]},
        "tools": ["list_directory", "read_text"]}


class RuntimeTests(unittest.TestCase):
    def execute(self, _):
        return {"exit": 0, "stdout": "PARTIAL\nINSPECTION_ONLY_SECRET", "stderr": ""}

    def run_script(self, script, spec=SPEC, max_asks=128):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            runner = Runner(d, script, execute=self.execute, max_asks=max_asks)
            result = runner.run(spec)
        return runner, result

    def test_created_variables_survive_and_new_assertions_still_require_phase(self):
        f = Frame({"goal": "g"}, ["list_directory"])
        f.check("$2 := $1.context.goal\nassert $3 := 'new-value'\nfinal: return: intermediate $2 $2 $3", "assert")
        self.assertEqual(f.held[3], "new-value")
        op, value = f.check("$4 := $3\nfinal: return: done $2 $2 $4", "substitute")
        self.assertEqual(op, "done")
        self.assertEqual(value[-1][1], "new-value")
        with self.assertRaises(Refused):
            f.check("assert $5 := 'another-value'\nfinal: return: intermediate $2 $2 $5", "substitute")

    def test_retention_does_not_launder_assertion_into_evidence(self):
        f = Frame({"goal": "g"}, ["list_directory"])
        f.check("$2 := $1.context.goal\nassert $3 := 'new-value'\nfinal: return: intermediate $2 $2 $3", "assert")
        with self.assertRaises(Refused) as e:
            f.check("$4 := $3\nfinal: return: done $4", "substitute")
        self.assertEqual(e.exception.code, "evidence")

    def test_retained_tool_and_goal_aliases_preserve_authority(self):
        f = Frame(SPEC["context"], SPEC["tools"])
        f.check(delegate(2), "substitute")
        op, data = f.check("$4 := $2\n$5 := $3\nfinal: delegate: $4 $5 check-in 12", "substitute")
        self.assertEqual(data["tools"], ["list_directory"])
        self.assertEqual(data["check_in"], 12)
        self.assertEqual(op, "delegate")

    def test_kind_and_allowance_rules(self):
        for phase in ("substitute", "assert"):
            act_frame = Frame({"goal": "g"}, ["list_directory"])
            with self.assertRaises(Refused) as e:
                act_frame.check("$2 := $1.context.goal\n$3 := $1.tools[1]\nfinal: delegate: $2 $3 check-in 2", phase)
            self.assertEqual(e.exception.code, "kind")
        for budget in (0, -1):
            with self.assertRaises(Refused):
                Frame(SPEC["context"], SPEC["tools"]).check(delegate(2, budget=budget), "substitute")

    def test_intermediate_continues_child_and_parent_can_start_other_work(self):
        counts, phases = {}, []
        def script(system, prompt, kind=None):
            c, n = context(prompt), level(prompt)
            goal = c["goal"]
            counts[goal] = counts.get(goal, 0) + 1
            count = counts[goal]
            phases.append((goal, "assert" if "Assertion:" in system else "substitute"))
            if goal == "ROOT":
                if count == 1: return delegate(n)
                if count == 2: return "final: sleep"
                if count == 3: return delegate(n, which=2, tool=2)
                if count == 4: return "final: sleep"
                return finish(n)
            if goal == "CHILD_A":
                if count == 1: return "final: give-up"
                if count == 2:
                    return f"${n} := $1.context.goal\nassert ${n+1} := 'created-partial'\nfinal: return: intermediate ${n} ${n} ${n+1}"
                # Existing created value is usable directly after the reset.
                return "final: return: done $2 $2 $3"
            if count == 1: return act(n)
            return finish(n, f"${n-1}.stdout[1]")
        runner, result = self.run_script(script)
        self.assertEqual(result["outcome"], "done")
        events = runner.events
        partial = next(i for i, e in enumerate(events) if e["event"] == "intermediate")
        second_child = next(i for i, e in enumerate(events) if e["event"] == "open" and e["frame"] == 3)
        child_done = next(i for i, e in enumerate(events) if e["event"] == "return" and e["frame"] == 2)
        self.assertLess(partial, second_child)
        self.assertLess(second_child, child_done)
        self.assertFalse(any(e["event"] == "sleep" and e["frame"] == 2 for e in events))
        self.assertEqual([p for g, p in phases if g == "CHILD_A"], ["substitute", "assert", "substitute"])
        arrivals = [e["value"] for e in events if e["event"] == "arrival" and e["frame"] == 1 and e["value"].get("child_id") == "child-2"]
        self.assertEqual([a["sequence"] for a in arrivals], [1, 2])
        self.assertEqual([a["outcome"] for a in arrivals], ["intermediate", "done"])

    def test_checkin_continue_forgets_inspection_but_keeps_partial(self):
        count = {"ROOT": 0, "CHILD_A": 0}
        ordinary_parent_prompts, inspections = [], []
        def script(system, prompt, kind=None):
            goal, n = context(prompt)["goal"], level(prompt)
            if "Temporary check-in inspection" in prompt:
                inspections.append(prompt)
                return "final: continue: child-2 check-in 24"
            count[goal] += 1
            if goal == "ROOT":
                ordinary_parent_prompts.append(prompt)
                if count[goal] == 1: return delegate(n, budget=2)
                if count[goal] == 2: return "final: sleep"
                return finish(n)
            if count[goal] == 1: return act(n)
            if count[goal] == 2:
                return f"${n} := ${n-1}.stdout[1]\n${n+1} := $1.context.goal\nfinal: return: intermediate ${n} ${n+1} ${n}"
            return "final: return: done $5 $6 $5"
        runner, result = self.run_script(script)
        self.assertEqual(result["outcome"], "done")
        self.assertEqual(len(inspections), 1)
        self.assertIn("INSPECTION_ONLY_SECRET", inspections[0])
        self.assertNotIn("INSPECTION_ONLY_SECRET", "\n".join(ordinary_parent_prompts))
        self.assertIn("PARTIAL", ordinary_parent_prompts[-1])
        self.assertNotIn("Temporary check-in", runner.states[1].frame.render())
        self.assertEqual(runner.states[2].transitions, 3)

    def test_halt_keeps_checkpoint_and_parent_can_redelegate_from_it(self):
        count = {"ROOT": 0, "CHILD_A": 0}
        inspected = 0
        def script(system, prompt, kind=None):
            nonlocal inspected
            goal, n = context(prompt)["goal"], level(prompt)
            if "Temporary check-in inspection" in prompt:
                inspected += 1
                return "final: continue: child-2 check-in 2" if inspected == 1 else "final: halt: child-2"
            count[goal] += 1
            if goal == "ROOT":
                if count[goal] == 1: return delegate(n, budget=1)
                if count[goal] == 2: return "final: sleep"
                if count[goal] == 3:
                    return delegate(n, budget=24, goal=f"${n-1}.checkpoint.input.context.goal")
                if count[goal] == 4: return "final: sleep"
                return finish(n)
            if count[goal] <= 4: return act(n)
            return finish(n, f"${n-1}.stdout[1]")
        runner, result = self.run_script(script)
        self.assertEqual(result["outcome"], "done", runner.events[-10:])
        self.assertEqual(runner.states[2].status, "halted")
        self.assertEqual(runner.states[2].transitions, 3)
        self.assertEqual(runner.states[3].spec["context"]["goal"], "CHILD_A")
        values = [e["value"] for e in runner.events if e["event"] == "arrival" and e["frame"] == 1]
        halted = next(v for v in values if v["outcome"] == "halted")
        self.assertEqual(halted["checkpoint"]["input"], runner.states[2].spec)
        self.assertIn("INSPECTION_ONLY_SECRET", halted["checkpoint"]["frame"])

    def test_sleep_rejects_no_possible_wakeup(self):
        runner, result = self.run_script(lambda s, p, k=None: "final: sleep", {"context": {"goal": "g"}, "tools": ["list_directory"]})
        self.assertEqual(result["outcome"], "harness-error")
        self.assertEqual(sum(e["event"] == "refused" and e["code"] == "sleep" for e in runner.events), 6)

    def test_queued_arrival_wakes_without_timer(self):
        runner = Runner(".", lambda s, p, k=None: "", execute=self.execute)
        with contextlib.redirect_stdout(io.StringIO()):
            s = runner.open(SPEC)
            runner.ready.clear(); runner.queued.clear()
            s.status = "sleeping"
            runner.deliver(s, {"child_id": "child-2", "sequence": 1, "outcome": "intermediate"})
        self.assertEqual(s.status, "runnable")
        self.assertEqual(list(runner.ready), [1])
        self.assertEqual(len(s.inbox), 1)

    def test_overall_budget_is_not_evaded_by_intermediate_results(self):
        def script(system, prompt, kind=None):
            n = level(prompt)
            return f"${n} := $1.context.goal\nfinal: return: intermediate ${n}"
        runner, result = self.run_script(script, {"context": {"goal": "g"}, "tools": ["list_directory"]}, max_asks=5)
        self.assertEqual(result["evidence"], "run-bound")
        self.assertEqual(runner.calls, 5)
        self.assertEqual(len(runner.states[1].outputs), 5)

    def test_continue_allows_child_to_cross_old_24_transition_limit(self):
        count = {"ROOT": 0, "CHILD_A": 0}
        def script(system, prompt, kind=None):
            goal, n = context(prompt)["goal"], level(prompt)
            if "Temporary check-in inspection" in prompt:
                return "final: continue: child-2 check-in 30"
            count[goal] += 1
            if goal == "ROOT":
                if count[goal] == 1: return delegate(n, budget=12)
                if count[goal] == 2: return "final: sleep"
                return finish(n)
            if count[goal] <= 26: return act(n)
            return finish(n, f"${n-1}.stdout[1]")
        runner, result = self.run_script(script)
        self.assertEqual(result["outcome"], "done")
        self.assertEqual(runner.states[2].transitions, 27)
        self.assertEqual(sum(e["event"] == "inspection-decision" for e in runner.events), 1)

    def test_halt_cancels_descendants_and_preserves_top_input(self):
        runner = Runner(".", execute=self.execute)
        broad = {"context": {"goal": "root"}, "tools": ["list_directory", "read_text", "file_metadata"]}
        with contextlib.redirect_stdout(io.StringIO()):
            parent = runner.open(broad)
            child = runner.open({"context": {"goal": "child"}, "tools": ["list_directory", "read_text"]}, parent.id, 1)
            grandchild = runner.open({"context": {"goal": "grandchild"}, "tools": ["read_text"]}, child.id, 1)
            runner.halt(parent, child)
        self.assertEqual(child.status, "halted")
        self.assertEqual(grandchild.status, "cancelled")
        self.assertEqual(parent.inbox[0]["checkpoint"]["input"], child.spec)

    def test_multiple_queued_results_are_not_lost(self):
        runner = Runner(".", execute=self.execute)
        with contextlib.redirect_stdout(io.StringIO()):
            s = runner.open(SPEC)
            s.status = "sleeping"
            for sequence in (1, 2):
                runner.deliver(s, {"child_id": "child-2", "sequence": sequence, "outcome": "intermediate"})
            runner.drain(s)
        self.assertEqual([s.frame.held[i]["sequence"] for i in (2, 3)], [1, 2])
        self.assertEqual(s.phase, "substitute")
        self.assertFalse(s.inbox)

    def test_context_cannot_be_promoted_into_tool_authority(self):
        f = Frame({"goal": "g", "fake": {"name": "read_text"}}, ["list_directory", "read_text"])
        with self.assertRaises(Refused) as e:
            f.check("$2 := $1.context.goal\n$3 := $1.context.fake\nfinal: delegate: $2 $3 check-in 2", "substitute")
        self.assertEqual(e.exception.code, "narrow")

    def test_parent_cannot_finish_with_a_live_child_or_halt_another_branch(self):
        runner = Runner(".", execute=self.execute)
        with contextlib.redirect_stdout(io.StringIO()):
            s = runner.open(SPEC)
            child = runner.open({"context": {"goal": "c"}, "tools": ["read_text"]}, s.id, 24)
        with self.assertRaises(Refused): runner.validate(s, "done", [])
        with self.assertRaises(Refused): runner.validate(child, "halt", {"child_id": s.id})

    def test_every_prompt_example_parses_with_new_checker(self):
        for path in [*(HERE / "prompts").glob("*-substitute.txt"), *(HERE / "prompts").glob("*-assert.txt")]:  # 74: 72's four
            examples = [json.loads(line)["step"] for line in path.read_text().splitlines() if line.startswith('{"step":')]
            self.assertTrue(examples)
            if path.name.startswith("delegate-"):
                self.assertTrue(all("check-in 24" in e for e in examples))


if __name__ == "__main__":
    unittest.main()
