"""74's programs (75 runs them on Downloads), offline: canned replies over a real directory of eight lists, eggs in list-6."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
import unittest

os.environ["PROGRAMS"] = "1"
HERE = Path(__file__).resolve().parent
m = runpy.run_path(str(HERE / "step.py"))
Refused, Runner = m["Refused"], m["Runner"]


def received(prompt):
    return json.JSONDecoder().raw_decode(prompt.split("var $1: received\n", 1)[1])[0]


def level(prompt):
    return int(re.search(r"^Next free level: \$(\d+)", prompt, re.M)[1])


ACT_ROOT = '''c = received.context
for n in tools.ls(c.directory).stdout.lines():
    r = tools.cat(c.directory + n)
    if words(r.stdout, "eggs"):
        done(r.exit, words(c.goal, "which file"), n)
give_up()'''

DELEGATE_ROOT = '''c = received.context
listing = delegate(c.goal, [received.tools[0]], details=[c.directory])
if listing.status.text != "completed":
    give_up()
for n in listing.answers[0].value.lines():
    r = delegate(words(c.goal, "mentions eggs"), [received.tools[1]], details=[c.directory, n])
    if r.status.text == "completed":
        done(r.EVIDENCE, words(c.goal, "which file"), n)
give_up()'''

CAT_CHILD = '''c = received.context
r = tools.cat(c.details[0] + c.details[1])
if words(r.stdout, "eggs"):
    done(r.stdout, c.goal, r.stdout)
give_up()'''


class Canned:
    """The model: a reply for each frame, by the tools it holds and its phase."""
    def __init__(self, root):
        self.root, self.asks = root, []

    def __call__(self, system, prompt, kind=None):
        r = received(prompt)
        tools = [t["name"] for t in r["tools"]]
        assertp = "assert $n := VALUE" in system
        self.asks.append((tools, assertp, "{LIBRARY}" not in system and "Programs" in system))
        n = level(prompt)
        if tools == ["ls", "cat"]:
            if "Your program was refused: evidence" in prompt:
                return {"program": DELEGATE_ROOT.replace("EVIDENCE", "evidence")}
            return {"program": self.root}
        if tools == ["ls"]:  # the listing child writes steps, not a program
            if n == 2:
                return "$2 := $1.tools[1].name\n$3 := $1.context.details[1]\nfinal: act: $2 $3"
            return f"${n} := ${n-1}.exit\n${n+1} := $1.context.goal\n${n+2} := ${n-1}.stdout\nfinal: return: done ${n} ${n+1} ${n+2}"
        if assertp:  # a cat child that gave up: the file does not mention eggs
            return f"${n} := ${n-1}.stdout\n${n+1} := $1.context.goal\nfinal: return: failed ${n} ${n+1}"
        return {"program": CAT_CHILD}


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        e = Path(self.tmp.name) / "e"
        e.mkdir()
        for i in range(1, 9):
            (e / f"list-{i}.txt").write_text(f"list {i}\nmilk\n" + ("eggs\n" if i == 6 else "bread\n"))
        self.spec = {"context": {"goal": "which file in this directory mentions eggs", "directory": str(e)},
                     "tools": ["ls", "cat"]}

    def tearDown(self):
        self.tmp.cleanup()

    def run_with(self, root, k):
        canned = Canned(root)
        runner = Runner(self.tmp.name, ask_fn=canned, k=k)
        with contextlib.redirect_stdout(io.StringIO()):
            result = runner.run(self.spec)
        return result, runner, canned

    def events(self, runner, name, **kw):
        return [e for e in runner.events if e["event"] == name and all(e.get(k) == v for k, v in kw.items())]

    def test_k2_the_root_acts_with_one_program(self):
        result, runner, canned = self.run_with(ACT_ROOT, 2)
        self.assertEqual(result["outcome"], "done", result)
        self.assertEqual(result["answers"], [{"goal": "which file", "value": "list-6.txt"}])
        self.assertEqual(len(canned.asks), 1)
        self.assertEqual(len(self.events(runner, "act", program=True)), 7)  # ls, then cat up to list-6
        self.assertEqual(len(self.events(runner, "transition", frame=1)), 1)  # one program, one transition

    def test_k1_the_root_delegates_one_child_per_file(self):
        result, runner, canned = self.run_with(DELEGATE_ROOT.replace("EVIDENCE", "evidence"), 1)
        self.assertEqual(result["outcome"], "done", result)
        self.assertEqual(result["answers"], [{"goal": "which file", "value": "list-6.txt"}])
        self.assertEqual(result["evidence"], "list 6\nmilk\neggs\n")  # the cat child's evidence, cited by the root
        opens = self.events(runner, "open")
        self.assertEqual([o["spec"]["tools"] for o in opens], [["ls", "cat"], ["ls"]] + [["cat"]] * 6)
        self.assertTrue(all(o["check_in"] is None for o in opens[1:]))
        self.assertEqual(len(self.events(runner, "delegate", frame=1, program=True)), 7)
        self.assertEqual(len(self.events(runner, "transition", frame=1)), 1)
        self.assertEqual(self.events(runner, "act", program=True, frame=1), [])  # the parent never touched a tool
        # five cat children gave up, then failed in the assert phase, by step; list-6's returned done
        self.assertEqual(sum(e["result"]["outcome"] == "failed" for e in self.events(runner, "return")), 5)
        self.assertEqual(self.events(runner, "queued"), [])  # a program's children return to it, not the inbox

    def test_a_childs_answer_is_not_evidence(self):
        result, runner, _ = self.run_with(DELEGATE_ROOT.replace("EVIDENCE", "answers[0].value"), 1)
        refused = self.events(runner, "refused", frame=1, program=True)
        self.assertEqual([r["code"] for r in refused], ["evidence"])
        self.assertEqual(result["outcome"], "done", result)  # asked again, it cited the child's evidence
        # what ran before the refusal stands: the second program's children are opened after the first's
        self.assertEqual(len(self.events(runner, "open")), 1 + 7 + 7)

    def test_a_delegate_program_cannot_call_a_tool(self):
        result, runner, _ = self.run_with("tools.ls(received.context.directory)", 1)
        self.assertEqual(result["outcome"], "harness-error")  # refused six times
        self.assertTrue(all("undefined: tools" in r["why"] for r in self.events(runner, "refused", frame=1)))
        self.assertEqual(self.events(runner, "act"), [])

    def test_a_program_writes_in_the_substitute_phase_only(self):
        runner = Runner(self.tmp.name, ask_fn=None, k=2)
        with contextlib.redirect_stdout(io.StringIO()):
            s = runner.open(self.spec)
        s.phase = "assert"
        with self.assertRaises(Refused) as e:
            runner.program(s, ACT_ROOT)
        self.assertEqual(e.exception.code, "program")

    def test_a_delegation_check_in_is_a_steps_alone(self):
        f = m["Frame"](self.spec["context"], ["ls", "cat"], 1)
        with self.assertRaises(Refused) as e:
            f.check("$2 := $1.context.goal\n$3 := $1.tools[1]\nfinal: delegate: $2 $3", "substitute")
        self.assertEqual(e.exception.code, "check-in")
        with self.assertRaises(Refused) as e:
            f.check("$2 := $1.context.goal\n$3 := $1.tools[1]\nfinal: delegate: $2 $3 check-in 4", "substitute", program=True)
        self.assertEqual(e.exception.code, "check-in")

    def test_the_library_section_is_the_frames_own(self):
        runner = Runner(self.tmp.name, ask_fn=None, k=1)
        with contextlib.redirect_stdout(io.StringIO()):
            root = runner.open(self.spec)
            child = runner.open({"context": {"goal": "g"}, "tools": ["cat"]}, root.id, None)
        self.assertIn("delegate(g, [t, ...]", runner.library(root))
        self.assertNotIn("tools.", runner.library(root))
        self.assertIn("tools.cat(", runner.library(child))
        self.assertNotIn("tools.ls(", runner.library(child))

    def test_a_run_with_programs_replays_and_resumes(self):
        """run.py's replay: a trace cut short replays every recorded ask and call, hashes matching,
        programs included, then goes live and ends as the whole run did."""
        whole, runner, _ = self.run_with(DELEGATE_ROOT.replace("EVIDENCE", "evidence"), 1)
        recorded = [e for e in runner.events if e["event"] in ("ask", "act")]
        cut = recorded[:len(recorded) // 2]
        self.assertTrue(any(isinstance(e.get("step"), dict) for e in cut) and any(e["event"] == "act" for e in cut))
        replayer = runpy.run_path(str(HERE / "run.py"))["replayer"]
        live = Canned(DELEGATE_ROOT.replace("EVIDENCE", "evidence"))
        shell = m["Shell"](self.tmp.name)
        ask, execute, state = replayer(cut, live, shell.execute)
        again = Runner(self.tmp.name, ask_fn=ask, execute=execute, k=1)
        with contextlib.redirect_stdout(io.StringIO()):
            result = again.run(self.spec)
        self.assertEqual(result, whole)
        self.assertEqual(state["index"], len(cut))
        self.assertEqual(state["asks"] + len(live.asks), runner.calls)
        self.assertEqual(again.events, runner.events)

    def test_a_leaf_names_its_file_by_the_calls_argv(self):
        """75: an arrival holds its call, so a file a leaf was given by name is a part of what arrived."""
        spec = {"context": {"goal": "show this file", "details": [self.spec["context"]["directory"], "list-6.txt"]},
                "tools": ["cat"]}
        program = "c = received.context\nr = tools.cat(c.details[0] + c.details[1])\ndone(r.stdout, c.goal, r.argv[1])"
        runner = Runner(self.tmp.name, ask_fn=lambda system, prompt, kind=None: {"program": program}, k=1)
        with contextlib.redirect_stdout(io.StringIO()):
            result = runner.run(spec)
        self.assertEqual(result["outcome"], "done", result)
        self.assertEqual(result["answers"][0]["value"], self.spec["context"]["directory"] + "/list-6.txt")

    def test_a_run_stopped_by_a_refusal_bound_resumes_at_that_turn(self):
        """A child that meets the refusal bound stops the run, as in 72. Resumed, everything before that
        child's turn replays, hashes matching, and the turn is asked afresh."""
        good = DELEGATE_ROOT.replace("EVIDENCE", "evidence")
        class Stuck(Canned):  # the list-3 child writes a literal, every attempt
            def __call__(self, system, prompt, kind=None):
                if '"list-3.txt"' in prompt and received(prompt)["tools"][0]["name"] == "cat":
                    self.asks.append("stuck")
                    return {"program": 'tools.cat("list-3.txt")'}
                return super().__call__(system, prompt)
        stuck = Stuck(good)
        runner = Runner(self.tmp.name, ask_fn=stuck, k=1)
        with contextlib.redirect_stdout(io.StringIO()):
            stopped = runner.run(self.spec)
        self.assertEqual(stopped["evidence"], "refusal-bound")
        events = runner.events + [{"event": "result", "result": stopped}]
        run = runpy.run_path(str(HERE / "run.py"))
        replay, after = run["resume_point"](events)
        self.assertEqual(after, "refusal-bound")
        self.assertEqual(len([e for e in replay if e["event"] == "ask"]), runner.calls - 6)  # all but the six refused
        live = Canned(good)
        ask, execute, state = run["replayer"](replay, live, m["Shell"](self.tmp.name).execute)
        again = Runner(self.tmp.name, ask_fn=ask, execute=execute, k=1)
        with contextlib.redirect_stdout(io.StringIO()):
            result = again.run(self.spec)
        self.assertEqual(result["outcome"], "done", result)
        self.assertEqual(result["answers"], [{"goal": "which file", "value": "list-6.txt"}])
        self.assertEqual(state["index"], len(replay))

    def test_the_prompt_examples_are_programs(self):
        for kind in ("act", "delegate"):
            lines = (HERE / "prompts" / f"{kind}-programs.txt").read_text().splitlines()
            self.assertTrue([json.loads(l)["program"] for l in lines if l.startswith('{"program":')])
            self.assertIn("{LIBRARY}", m["PROGRAM_PROMPTS"][kind])


if __name__ == "__main__":
    unittest.main()
