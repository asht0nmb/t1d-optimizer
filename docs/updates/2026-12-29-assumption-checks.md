# 2026-12-29: Proposed checks for the pattern records

The owner asked that the assumptions behind the forecasting patterns be clear,
auditable and strong. Records 0304 (unlogged rises), 0306 (set wear) and
0307 (day drift) now each have a "Proposed checks" section. It lists the
tests each finding should pass and why. The checks have been run once on
the stored history. The results are personal, so they are in the private
assumption register in the project files, not here. No code changed. The
checks will move into the code once the owner has reviewed the records.

One check of the method itself matters beyond these records: a chance test
for set wear has to keep the real spacing of set changes. A test built from
random change times produces a false effect.
