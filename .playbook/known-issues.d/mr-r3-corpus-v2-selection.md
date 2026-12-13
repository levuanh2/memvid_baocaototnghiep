# Corpus v2 import preserved gold evidence but dropped the selected evaluation sources

**Root cause:** The candidate carries explicit selected document IDs separate from its relevance labels. Review import retained the relevance labels only. Both adapters read `selected_sources`, so a frozen reviewed query could run with no explicit source selection. The coarse imported answerability value also discarded the distinction between partial answers and full answers, or between scope and corpus insufficiency.

**Fix:** Preserve selected stable document IDs and the detailed answerability label in imported v2 rows, alongside the unchanged coarse scoring labels. Validate selected IDs against the reviewed split and corpus; validate every candidate/evidence source against its selection. Run the read-only Corpus v2 audit before human annotation.

**Regression coverage:** Dataset v2 tests exercise the actual review import, a third document outside explicit selection, rejected aliases, missing IDs, missing quotations, duplicate spans, and the 300-row integrity report. Serving authorization and adapter policy are unchanged.
