import contextlib
import io
from pathlib import Path
import re
import runpy
import tempfile
import unittest

m = runpy.run_path(str(Path(__file__).with_name("step.py")))
Frame, Refused, Runner = m["Frame"], m["Refused"], m["Runner"]


class RuntimeTests(unittest.TestCase):
    def test_kind_and_phase_are_independent(self):
        for phase in ("substitute", "assert"):
            for tools, op in [(["cat"], "delegate"), (["cat", "wc"], "act")]:
                f = Frame({"goal": "read"}, tools)
                with self.assertRaises(Refused) as e:
                    f.check(f"$2 := $1.context.goal\nfinal: {op}: $2", phase)
                self.assertEqual(e.exception.code, "kind")

    def test_narrowing_and_authority(self):
        f = Frame({"goal": "read", "fake": {"name": "rm"}}, ["cat", "wc"])
        for tool_lines, final in [
            ("$3 := $1.tools[1]\n$4 := $1.tools[2]", "$2 $3 $4"),
            ("$3 := $1.context.fake", "$2 $3")]:
            with self.assertRaises(Refused) as e:
                f.check("$2 := $1.context.goal\n" + tool_lines + "\nfinal: delegate: " + final, "assert")
            self.assertEqual(e.exception.code, "narrow")
        _, spec = f.check("$2 := $1.context.goal\n$3 := $1.tools[1]\nfinal: delegate: $2 $3", "substitute")
        self.assertEqual(spec, {"context": {"goal": "read", "details": []}, "tools": ["cat"]})

    def test_act_reset_requires_new_giveup(self):
        calls = []
        def ask(system, prompt):
            n = int(re.search(r"Next free level: \$(\d+)", prompt)[1])
            phase = "assert" if "Assertion:" in system else "substitute"
            calls.append(phase)
            if len(calls) in (1, 3):
                return "final: give-up"
            if len(calls) in (2, 4):
                return f"${n} := $1.tools[1].name\nassert ${n+1} := 'new-{len(calls)}'\nfinal: act: ${n} ${n+1}"
            return f"${n} := ${n-1}.exit\nfinal: return: done ${n}"
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            runner = Runner(d, ask, execute=lambda _: {"exit": 0, "stdout": "", "stderr": ""})
            result = runner.run({"context": {"goal": "test"}, "tools": ["cat"]})
        self.assertEqual(result["outcome"], "done")
        self.assertEqual(calls, ["substitute", "assert", "substitute", "assert", "substitute"])

    def test_delegate_reset_child_starts_substitute_and_scope_isolated(self):
        calls, child_prompts = [], []
        def ask(system, prompt):
            n = int(re.search(r"Next free level: \$(\d+)", prompt)[1])
            kind = "delegate" if "final: delegate:" in system else "act"
            phase = "assert" if "Assertion:" in system else "substitute"
            calls.append((kind, phase))
            if kind == "delegate":
                if len(calls) in (1, 6): return "final: give-up"
                if phase == "assert":
                    return f"assert ${n} := 'read the child input'\n${n+1} := $1.tools[1]\nfinal: delegate: ${n} ${n+1}"
                return f"${n} := ${n-1}.evidence\nfinal: return: done ${n}"
            child_prompts.append(prompt)
            if phase == "substitute" and "arrived" not in prompt: return "final: give-up"
            if phase == "assert":
                return f"${n} := $1.tools[1].name\nassert ${n+1} := 'child-value'\nfinal: act: ${n} ${n+1}"
            return f"${n} := ${n-1}.exit\nfinal: return: done ${n}"
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            runner = Runner(d, ask, execute=lambda _: {"exit": 0, "stdout": "", "stderr": ""})
            result = runner.run({"context": {"goal": "finish", "private": "SECRET_CONTEXT"}, "tools": ["cat", "wc"]})
        self.assertEqual(result["outcome"], "done")
        self.assertEqual(calls, [("delegate", "substitute"), ("delegate", "assert"),
                                ("act", "substitute"), ("act", "assert"), ("act", "substitute")]*2
                         + [("delegate", "substitute")])
        self.assertTrue(all("SECRET_CONTEXT" not in p and '"name": "wc"' not in p for p in child_prompts))
        self.assertTrue(all('final: give-up' not in p for p in child_prompts))

    def test_old_assertion_cannot_bypass_reset(self):
        f = Frame({"goal": "read"}, ["cat"])
        f.check("$2 := $1.tools[1].name\nassert $3 := 'new-value'\nfinal: act: $2 $3", "assert")
        with self.assertRaises(Refused) as e:
            f.check("final: act: $2 $3", "substitute")
        self.assertEqual(e.exception.code, "phase")

    def test_nested_delegates_narrow_until_act(self):
        parent = Frame({"goal": "read"}, ["ls", "cat", "wc"])
        _, spec = parent.check("$2 := $1.context.goal\n$3 := $1.tools[1]\n$4 := $1.tools[2]\nfinal: delegate: $2 $3 $4", "substitute")
        child = Frame(spec["context"], spec["tools"])
        self.assertEqual(child.kind, "delegate")
        _, spec = child.check("$2 := $1.context.goal\n$3 := $1.tools[2]\nfinal: delegate: $2 $3", "substitute")
        self.assertEqual(Frame(spec["context"], spec["tools"]).kind, "act")

    def test_giveup_does_not_permit_another_giveup_in_assert(self):
        f = Frame({"goal": "read"}, ["cat"])
        with self.assertRaises(Refused):
            f.check("final: give-up", "assert")

    def test_changing_bound_changes_kind_not_phase_permissions(self):
        f = Frame({"goal": "read"}, ["cat", "wc"], k=2)
        self.assertEqual(f.kind, "act")
        with self.assertRaises(Refused):
            f.check("$2 := $1.tools[1].name\nassert $3 := 'new-value'\nfinal: act: $2 $3", "substitute")

    def test_paths_stay_in_case(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(Runner(d).exec_tool(["cat", "/etc/passwd"])["exit"], 126)


if __name__ == "__main__":
    unittest.main()
