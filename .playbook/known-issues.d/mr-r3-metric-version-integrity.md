# Retrieval exports could hide a mixed-version run

The v2 exporter replaced any per-row version with the run manifest's label.
A mixed-version run could therefore look homogeneous. F1 also used to skip
no-gold rows before checking their version.

Now contradictory row labels and unsupported manifest labels are rejected
before output, and F1 checks version consistency before excluding rows that
cannot be scored. Historical rows without version fields still use v1.
Regression tests exercise conflicting manifests and unscored rows.
