package main

import (
	"bufio"
	"encoding/json"
	"io"
	"skyra/typesys-prototype/act"
	"strings"
	"testing"
)

const req = `{"held": {"1": ["which file in this directory mentions eggs:\n/t/m", {"name": "ls"}, {"name": "cat"}]},
 "next": 2, "tools": {"ls": "$1[2].name", "cat": "$1[3].name"},
 "program": "d = received[0].lines()[1]\nfor n in tools.ls(d).stdout.lines():\n    r = tools.cat(d + n)\n    if words(r.stdout, \"eggs\"):\n        done(r.exit, words(received[0], \"which file\"), n)\ngive_up()\n"}
`

// driver plays the driver over the pipe: it answers each act from out, or
// refuses the act whose argv ends in refuse, and returns the end.
func driver(t *testing.T, program string, out map[string]string, refuse string) (end, []string) {
	t.Helper()
	toHelper, helperIn := io.Pipe()
	helperOut, fromHelper := io.Pipe()
	done := make(chan error, 1)
	go func() { done <- run(toHelper, fromHelper, false); fromHelper.Close() }()
	enc := json.NewEncoder(helperIn)
	if program != "" {
		var r map[string]any
		json.Unmarshal([]byte(req), &r)
		r["program"] = program
		enc.Encode(r)
	} else {
		io.WriteString(helperIn, req)
	}
	var argvs []string
	sc := bufio.NewScanner(helperOut)
	sc.Buffer(nil, 1<<20)
	for sc.Scan() {
		var m struct {
			Act *struct {
				Step string   `json:"step"`
				Argv []string `json:"argv"`
			} `json:"act"`
			End *end `json:"end"`
		}
		if err := json.Unmarshal(sc.Bytes(), &m); err != nil {
			t.Fatal(err)
		}
		if m.End != nil {
			if err := <-done; err != nil {
				t.Fatal(err)
			}
			return *m.End, argvs
		}
		argv := strings.Join(m.Act.Argv, " ")
		argvs = append(argvs, argv)
		if refuse != "" && strings.HasSuffix(argv, refuse) {
			enc.Encode(map[string]any{"refused": map[string]string{"code": "unread", "why": "refused by the driver"}})
			continue
		}
		enc.Encode(map[string]any{"arrival": map[string]any{"exit": 0, "stdout": out[argv], "stderr": ""}})
	}
	t.Fatal("no end")
	return end{}, nil
}

var listing = map[string]string{"ls /t/m": "a.txt\nb.txt\n", "cat /t/m/a.txt": "milk\n", "cat /t/m/b.txt": "eggs\n"}

func TestPipe(t *testing.T) {
	e, argvs := driver(t, "", listing, "")
	if e.Kind != "done" || e.Calls != 3 || e.Next != 16 || len(e.Steps) != 3 || e.Version == "" || len(e.ProgramSHA256) != 64 {
		t.Fatalf("%+v", e)
	}
	if strings.Join(argvs, "|") != "ls /t/m|cat /t/m/a.txt|cat /t/m/b.txt" {
		t.Fatal(argvs)
	}
	if !strings.HasSuffix(e.Final, "$13 := $12.exit\n$14 := $1[1] / \"which file\"\n$15 := $4.stdout[2]\nfinal: return: done $13 $14 $15") {
		t.Fatal(e.Final)
	}
}

// A refusal from the driver ends the program with its code; the calls before it stand.
func TestDriverRefusal(t *testing.T) {
	e, _ := driver(t, "", listing, "b.txt")
	if e.Kind != "refused" || e.Code != "unread" || e.Calls != 2 || e.Line != 3 {
		t.Fatalf("%+v", e)
	}
}

// An exit status arrives as a number and is used as its text.
func TestExitAsText(t *testing.T) {
	e, _ := driver(t, `r = tools.ls(received[0].lines()[1])
if r.exit.text == "0":
    give_up()`, listing, "")
	if e.Kind != "give-up" {
		t.Fatalf("%+v", e)
	}
}

func TestDoc(t *testing.T) {
	var b strings.Builder
	if err := run(strings.NewReader(req), &b, true); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(b.String(), "tools.cat(") || !strings.Contains(b.String(), "tools.ls(") {
		t.Fatal(b.String())
	}
}

// A delegate frame's program sends the delegation step, and the child's return comes back as the arrival.
func TestPipeDelegate(t *testing.T) {
	r := `{"kind": "delegate", "held": {"1": ["which file mentions eggs:\n/t/m", {"name": "ls"}, {"name": "cat"}]}, "next": 2,
 "program": "r = delegate(received[0], [received[1]])\ndone(r.evidence, words(received[0], \"which file\"), r.answers[0].value)\n"}
`
	var out strings.Builder
	in := r + `{"arrival": {"status": "completed", "evidence": "b.txt", "answers": [{"goal": "which file", "value": "b.txt"}]}}` + "\n"
	if err := run(strings.NewReader(in), &out, false); err != nil {
		t.Fatal(err)
	}
	lines := strings.Split(strings.TrimSpace(out.String()), "\n")
	if len(lines) != 2 || lines[0] != `{"delegate":{"step":"$2 := $1[1]\n$3 := $1[2]\nfinal: delegate: $2 $3"}}` {
		t.Fatalf("%q", lines)
	}
	var e struct{ End end }
	json.Unmarshal([]byte(lines[1]), &e)
	if e.End.Kind != "done" || e.End.Calls != 1 || e.End.Version != act.Version {
		t.Fatalf("%+v", e.End)
	}
}
