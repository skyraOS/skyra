# It needs a run that finishes

2026-11-28, after experiments 70 to 76.

Seven experiments on Downloads, 70 through 76, and no root result. Each new
experiment changed several things at once: the engine, the library, the
prompts, the model, the snapshot size. Then it ran once, stopped partway,
and the write-up explained why. So every lesson rests on a single run that
didn't finish. You can't tell whether a change helped, because nothing ever
got to the end to compare against.

The way the project is kept makes this worse:

- Every experiment is a copy of the previous folder. `frame.py` and
  `step.py` are duplicated nine times, and 76 copied 75 again.
- Nine experiments went uncommitted until 2026-11-28.
- 75's run 1 can't be replayed because its `skyra-act` binary is gone.

The project can't reproduce its own past, which is a strange gap for
something built on replay and provenance.

What to do:

- Get one run that finishes. Find the smallest task that does, even if it's
  20 files. Make it a fixed benchmark you rerun after every change.
- Change one thing per experiment.
- Run each version more than once.
- Keep one engine in one place, with each experiment as a configuration of
  it rather than a copy.

The tree spec is a good idea. Without a run that finishes to measure it
against, it'll get the same treatment as the others: one run that stops
partway and a thoughtful README about why.
