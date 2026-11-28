"""The driver with canned replies in place of the model: skyra-act and 67's checker, no model calls.
Usage: ./setup.sh && python3 -I test_driver.py"""
import contextlib, importlib.util, io, json, os, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "testdir")


def load(prompt):
    os.environ["PROMPT"] = prompt
    spec = importlib.util.spec_from_file_location(f"step_{prompt}", os.path.join(HERE, "step.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def drive(case, replies, prompt="program"):
    m = load(prompt)
    replies = list(replies)
    m.ask = lambda system, frame, note="": replies.pop(0)
    goal, tools = json.load(open(os.path.join(T, f"case-{case}.json")))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        m.run(goal, tools, T)
    return out.getvalue()


class Driver(unittest.TestCase):
    def test_find_eggs(self):
        log = drive("find-eggs", [{"program": """goal = received[0]
d = goal.lines()[1]
for n in tools.ls(d).stdout.lines():
    r = tools.cat(d + n)
    if words(r.stdout, "eggs"):
        done(r.exit, words(goal, "which file"), n)
give_up()"""}])
        self.assertIn("; 'which file': 'list-6.txt'", log)
        self.assertEqual(log.count("=== ran"), 7)  # ls, then list-1 .. list-6
        self.assertEqual(log.count("--- ask"), 1)

    def test_one_call_gathers(self):
        log = drive("cat-all", [{"program": """d = received[0].lines()[1]
r = tools.cat(*[d + n for n in tools.ls(d).stdout.lines()])
done(r.exit, words(received[0], "the contents of every file"), r.stdout)"""}])
        self.assertIn("apple pie\\nbanana pie\\ncherry pie\\nfig pie\\nplum pie", log)

    def test_literal_refused_then_a_step(self):
        log = drive("cat-a", [{"program": 'tools.cat("notes.txt")'},
                              {"step": "$2 := $1[2].name\n$3 := $1[1][2]\nfinal: act: $2 $3"},
                              {"step": "$5 := $1[3].name\n$6 := $1[1][2]\n$7 := $4.stdout[1]\nfinal: act: $5 $6+$7"},
                              {"step": '$9 := $8.exit\n$10 := $1[1] / "the contents"\n$11 := $8.stdout\nfinal: return: done $9 $10 $11'}])
        self.assertIn("REFUSED literal", log)
        self.assertIn("; 'the contents': 'hello from notes\\nsecond line\\n'", log)

    def test_continue_hands_back(self):
        log = drive("cat-a", [{"program": "tools.ls(received[0].lines()[1])"},
                              {"program": """d = received[0].lines()[1]
r = tools.cat(d + held(4).stdout.lines()[0])
done(r.exit, words(received[0], "the contents"), r.stdout)"""}])
        self.assertIn("--- program end: continue", log)
        self.assertIn("; 'the contents': 'hello from notes", log)
        self.assertEqual(log.count("--- ask"), 2)

    # the checker refuses what skyra-act wrote: the return's answer is not a part of what arrived
    def test_checker_refuses_a_final(self):
        log = drive("cat-a", [{"program": "done(received[0], words(received[0], 'the contents'), received[0])"},
                              {"step": "final: give-up"}])
        self.assertIn("REFUSED item", log)
        self.assertIn("=== give-up by model", log)

    def test_resume_sends_what_the_frame_gained(self):
        m = load("lines")
        m.SESSION.id, m.SESSION.body = None, ""
        first = "var $1: received\n  [1]: goal\nNext free level: $2"
        self.assertEqual(m.turn(first), first)  # a new session gets the whole frame
        m.SESSION.id = "s"
        grown = "var $1: received\n  [1]: goal\n$2 := $1[1]\nfinal: act: $2\nvar $3: arrived\n  {}\nNext free level: $4"
        self.assertEqual(m.turn(grown), "The frame continues:\n$2 := $1[1]\nfinal: act: $2\nvar $3: arrived\n  {}\nNext free level: $4")
        note = "\n\nYour step was refused: instr: x\nThe step:\ny"
        self.assertEqual(m.turn(grown, note), "Next free level: $4\n\nYour step was refused: instr: x\nThe step:\ny")
        m.turn("var $1: received\n  [1]: other\nNext free level: $2")  # not an extension: a new session
        self.assertIsNone(m.SESSION.id)

    def test_append_renders_no_line_twice(self):
        m = load("lines-append")
        goal, tools = json.load(open(os.path.join(T, "case-cat-a.json")))
        f = m.Frame(goal, tools)
        r1 = f.render()
        self.assertTrue(r1.startswith("var $1: received (next free level $2)\n") and "Next free level" not in r1)
        f.check("$2 := $1[2].name\n$3 := $1[1][2]\nfinal: act: $2 $3", m.SYSTEM)
        m.act(f, ["ls", os.path.join(T, "a")], T)
        r2 = f.render()
        self.assertTrue(r2.startswith(r1) and "var $4: arrived (next free level $5)" in r2)
        m.SESSION.id, m.SESSION.body = None, ""
        m.turn(r1)
        m.SESSION.id = "s"
        self.assertEqual(m.turn(r2), "The frame continues:\n" + r2[len(r1):].strip("\n"))
        self.assertEqual(m.turn(r2, "\n\nYour step was refused: instr: x"), "Your step was refused: instr: x")

    def test_append_keeps_refusals(self):
        log = drive("cat-a", [{"step": "final: act: $9"},
                              {"step": "$2 := $1[2].name\n$3 := $1[1][2]\nfinal: act: $2 $3"},
                              {"step": "final: give-up"}], prompt="lines-append")
        self.assertIn("REFUSED instr", log)
        m = load("lines-append")
        goal, tools = json.load(open(os.path.join(T, "case-cat-a.json")))
        f = m.Frame(goal, tools)
        r1 = f.render()
        f.refused("step", "instr: why\nfinal: act: $9")
        r2 = f.render()
        self.assertTrue(r2.startswith(r1) and r2.endswith("refused step: instr: why\n  final: act: $9"))
        f.check("$2 := $1[2].name\n$3 := $1[1][2]\nfinal: act: $2 $3", m.SYSTEM)
        m.act(f, ["ls", os.path.join(T, "a")], T)
        r3 = f.render()
        self.assertTrue(r3.startswith(r2), r3[len(r1):])  # the refusal stays before the step that followed it

    def test_ask_on_each_provider_path(self):  # every branch of ask() reaches its transport with what is sent
        for provider, resume in (("claude", False), ("claude", True), ("codex", False), ("codex", True)):
            os.environ["PROVIDER"], os.environ["RESUME"] = provider, "1" if resume else "0"
            m = load("lines-append")
            got = []
            fake = lambda system, sent, *session: (got.append(sent), '{"step": "final: give-up"}')[1]
            if provider == "codex":
                m.complete = fake
                m.CodexSession = lambda: type("S", (), {"thread": "t", "close": lambda self: None})()
            else:
                m.claude = fake
            self.assertEqual(m.ask("SYS", "var $1: received (next free level $2)"), {"step": "final: give-up"})
            self.assertEqual(got, ["var $1: received (next free level $2)"])
        os.environ["PROVIDER"], os.environ["RESUME"] = "claude", "0"

    def test_lines_prompt_has_no_library(self):
        self.assertFalse(load("lines").PROGRAMS)
        self.assertTrue(load("program").PROGRAMS)


if __name__ == "__main__":
    unittest.main()
