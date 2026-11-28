# Rigor is not correctness

The checker gives rigor: where a value came from, how it was cut, what a
frame may hand back. No harness gives correctness. A return is already a
judgment, made by the frame that returns, and again at the root by a model
or a person.

So "it checks provenance, not correctness" and "add a judge" are not
findings. When reviewing a run or a design, name a specific way it breaks,
or a better design: return shapes, contained failures, where creation may
enter, tools, asks per result.

# Don't overfit experiments

An experiment shows where the gaps are. When a case exposes one, record it
as an open question or a measured gap in the README. Don't add a mechanism
to make that case pass. Prefer fixes built from parts that already exist.
Keep the toy setups plain.
