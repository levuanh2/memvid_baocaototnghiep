# Round 4: development route disagreement audit

> Historical development diagnostic: prior cardinalities could be derived from gold evidence.
> See the [scope correction](DEVELOPMENT-SCOPE-CORRECTION.md) for the evidence-independent
> declared-primary replay and separately labeled all-row fallback. Synthetic scope was unaffected.

This is an engineering adjudication of all **66** misses from the v0 development
run on `1430b7fe732057946ebda53b0b7999805e618b31`, not human validation or route
ground truth. The 150 development questions are the only corpus cases used; the
mixed-split source file is filtered before projecting queries. No held-out cases
were evaluated or used to change rules. Candidate category mappings, label
provenance, candidate answers, and router test fixtures' expected labels are
unchanged. The prototype remains outside Round 3 and off the serving runtime.

## What the disagreements mean

Primary judgments are mutually exclusive per row. A finding may have secondary
contributors, which are noted without counting the row again.

| Primary judgment | All 66 | 23 originally expected D |
| --- | ---: | ---: |
| R: plausible router signal/intent defect or coverage gap | 38 | 16 |
| P: provisional category-to-route policy is not sufficient to label the optimal route | 21 | 6 |
| V: unresolved without evidence, disambiguation, or independent human review | 7 | 1 |

The D proxy covers 15 overview and 10 main-points cases. Even in that subset,
audience, dates and purposes get proxy D without necessarily requesting whole-source
synthesis. All 10 locator cases proxy to B but need a heading/section citation
contract that the current B fixture does not establish. An unanswerable candidate
tag is not a runtime empty-retrieval verdict; a fact-shaped question may reasonably
be offered scoped factual retrieval first. Leave labels unmodified and send these
cases to independent review before selecting policy or evaluating a rollout.

## Narrow language changes in v0.1

- Distinguish negation `đừng` from `dùng/dụng/đúng/dung` before accent folding.
  Recognize unaccented or mixed input for the imperative only in leading command context.
- Recognize direct deictic-source summaries and common whole-source summary forms.
  An exact summary frame ending in “là gì” is not also an independent definition.
  Require one selected source plus an explicit source cue for D. “Chương trình”
  alone is not a chapter cue. No route gets new source identities or authorization.
- Recognize explicit differences and procedure requests. An explicitly compound
  interrogative remains A even if both clauses look numerical. G still requires
  the separate trusted fixture observation of scoped empty retrieval.

No corpus IDs, source titles or provisional category values enter the router.
There is no production activation, automatic counterfactual, or real model use.

## Diagnostic comparison against the unchanged labels

Run at each revision: `cd BE && python -m evaluation.round4_router_eval --timing-repeats 30`.
Run at v0.1: `cd BE && python -m unittest evaluation.test_round4_shadow evaluation.test_round4_composition`.

| Diagnostic | v0 | v0.1 |
| --- | ---: | ---: |
| Development provisional agreement | 84/150 (56.0%) | 95/150 (63.3%) |
| D-proxy overview/main-points agreement | 2/25 | 11/25 |
| B-proxy factual/detail/locate agreement | 18/50 | 17/50 |
| A-proxy agreement | 64/75 | 67/75 |
| Existing synthetic provisional agreement | 12/14 | 12/14 |

The development confusion matrix for v0.1 (expected rows, predicted columns):

| Expected | A | B | D | G |
| --- | ---: | ---: | ---: | ---: |
| A | 67 | 8 | 0 | 0 |
| B | 33 | 17 | 0 | 0 |
| D | 11 | 3 | 11 | 0 |
| G | 0 | 0 | 0 | 0 |

Fourteen former disagreements now agree; three formerly aligned B cases
(`cv2_a2_q13`, `cv2_a3_q13`, `cv2_a5_q13`) now fall back to A for two
explicitly distinct requests. One original disagreement changes destination while
remaining unaligned. The three losses are shown rather than hiding the conservative
tradeoff to improve the proxy number. These are in-sample diagnostic comparisons,
not an estimate of generalization, answer quality, or production latency. The
unchanged synthetic suite still misses a non-deictic summary and a missing factual
cue; 30 executable fixture tests passed, including new negative controls.

## Per-row adjudication

### Originally expected D (23)

| Query ID | Candidate category | Proxy | v0 → v0.1 | Primary judgment | Reason |
| --- | --- | --- | --- | --- | --- |
| `cv2_a1_q02` | overview | D | A → B | P | Audience lookup, not a document synthesis; folded ‘dụng’ also mis-set negation. |
| `cv2_a1_q03` | overview | D | B → B | P | Effective date plus superseded policy asks for two specific facts, not a summary. |
| `cv2_a1_q04` | main_points | D | A → D | R | Direct main-points request; the terminal ‘là gì’ incorrectly adds definition. |
| `cv2_a1_q05` | main_points | D | A → A | R | Explicit subsection highlights need a focused summary cue not in the original lexicon. |
| `cv2_a2_q01` | overview | D | A → D | R | ‘Tài liệu này nói về gì’ is an explicit whole-document overview frame. |
| `cv2_a2_q02` | overview | D | A → A | P | Named objective lookup; category overview does not show that hierarchical synthesis is necessary. |
| `cv2_a2_q03` | overview | D | A → A | R | Explicit table-of-contents question; structural inventory is not detected as overview. |
| `cv2_a2_q04` | main_points | D | A → D | R | Direct main-points frame; ‘nội dung’ mis-set negation and ‘là gì’ mis-signaled definition. |
| `cv2_a2_q05` | main_points | D | A → A | R | Explicit key-point extraction from internship conditions is missing a phrasing/source cue. |
| `cv2_a3_q01` | overview | D | A → D | R | ‘Giới thiệu khái quát’ is a direct summary construction absent in the original lexicon. |
| `cv2_a3_q02` | overview | D | A → A | V | Protocols mentioned in one chapter may be a list lookup or a chapter synthesis. |
| `cv2_a3_q03` | overview | D | A → A | R | ‘Gồm những mục lớn nào’ requests the lecture structure; the overview intent was missed. |
| `cv2_a3_q04` | main_points | D | A → D | R | ‘Liệt kê các điểm chính’ in a named lecture is an explicit summary request. |
| `cv2_a3_q05` | main_points | D | A → D | R | Focused key-ideas request has summary intent but ‘bài giảng’ is not recognized as a source cue. |
| `cv2_a4_q01` | overview | D | A → D | R | Direct overview frame; the terminal ‘là gì’ is not a separate definition request. |
| `cv2_a4_q02` | overview | D | A → A | P | Two requests (coverage and organization), not clean hierarchical overview; ‘áp dụng’ also mis-set negation. |
| `cv2_a4_q03` | overview | D | B → B | P | Purpose of one manual is a focused factual question, not inherently an overview route. |
| `cv2_a4_q05` | main_points | D | A → A | R | Explicit subsection key-point request missed by the summary/source lexicon. |
| `cv2_a5_q01` | overview | D | A → D | R | Clear summary tied to the already selected source; deictic ‘nguồn đã chọn’ was not recognized. |
| `cv2_a5_q02` | overview | D | A → A | P | Applicability to a population is an audience lookup, not a broad summary; ‘áp dụng’ also mis-set negation. |
| `cv2_a5_q03` | overview | D | A → A | R | Asked for a document’s named rule groups, an outline prompt not detected as such. |
| `cv2_a5_q04` | main_points | D | A → D | R | Direct source highlights; deictic ‘nguồn này’ was not recognized. |
| `cv2_a5_q05` | main_points | D | A → A | R | Explicit key rules from a named source section are missing a summary construction. |

### Originally expected B (32)

| Query ID | Candidate category | Proxy | v0 → v0.1 | Primary judgment | Reason |
| --- | --- | --- | --- | --- | --- |
| `cv2_a1_q08` | fact | B | A → A | R | Grade conversion is a direct table lookup; ‘điểm chữ nào’ is an unrecognized factoid frame. |
| `cv2_a1_q09` | fact | B | A → A | R | Pass/fail criterion is a scoped lookup, but ‘như thế nào’ is read as open explanation. |
| `cv2_a1_q21` | locate | B | A → A | P | Section locator needs a citation/section contract; category ‘locate’ does not establish B. |
| `cv2_a1_q22` | locate | B | A → A | P | Table locator needs section evidence, not a generic B label. |
| `cv2_a2_q07` | fact | B | A → A | R | ‘Ngày nào’ is a narrow date lookup missing from the factoid cues. |
| `cv2_a2_q08` | fact | B | A → A | R | ‘Thời điểm nào’ is a deadline lookup missing from the factoid cues. |
| `cv2_a2_q10` | fact | B | A → A | R | Formatting lookup; ‘dùng’ mis-set negation and ‘cỡ chữ nào’ has no factoid cue. |
| `cv2_a2_q12` | detail | B | A → A | V | Outline of a required report could be a listed fact or a hierarchy lookup; needs evidence review. |
| `cv2_a2_q21` | locate | B | A → A | P | Section locator may be answerable from heading evidence; B is not established by category. |
| `cv2_a2_q22` | locate | B | A → A | P | Section locator needs citation/section evidence; the denial phrase is not a route label. |
| `cv2_a3_q07` | fact | B | A → A | R | Paired protocol and port lookup; ‘sử dụng’ mis-set negation. |
| `cv2_a3_q10` | fact | B | A → A | R | Port range lookup; ‘thông dụng’ mis-set negation. |
| `cv2_a3_q11` | detail | B | A → A | R | Direct information lookup; ‘đúng’ mis-set negation. |
| `cv2_a3_q12` | detail | B | A → A | V | The mitigation prompt could be a one-fact lookup or an explanation; ‘dùng’ also mis-set negation. |
| `cv2_a3_q21` | locate | B | A → A | P | Section locator needs its own evidence contract; ‘Nội dung’ also mis-set negation. |
| `cv2_a3_q22` | locate | B | A → A | P | ‘Bảng so sánh’ names the table; the user asks where it is, not to compare. B is unproven. |
| `cv2_a4_q06` | fact | B | A → A | R | Recommended varieties ask for a list lookup; ‘sử dụng’ mis-set negation. |
| `cv2_a4_q07` | fact | B | A → B | R | Direct seeding-rate lookup; ‘dùng’ mis-set negation. |
| `cv2_a4_q10` | fact | B | A → A | R | ‘Bao lâu’ asks duration; the numerical lexicon missed it. |
| `cv2_a4_q12` | detail | B | A → A | R | Instrument lookup; ‘dụng cụ’ mis-set negation. |
| `cv2_a4_q13` | detail | B | A → A | V | Two quantities plus partially answerable candidate evidence; deciding sufficiency needs evidence review. |
| `cv2_a4_q21` | locate | B | A → A | P | Storage-rule section locator needs heading provenance; B is not implied by ‘locate’. |
| `cv2_a4_q22` | locate | B | A → A | P | Table locator needs the section identity and a citation, not a generic factual route label. |
| `cv2_a5_q06` | fact | B | A → A | R | Opening-hours factoid missing a narrow ‘khung giờ nào’ cue. |
| `cv2_a5_q07` | fact | B | A → A | R | Direct identifier lookup; ‘là số nào’ is absent from the factoid cues. |
| `cv2_a5_q08` | fact | B | A → A | R | ‘Bao lâu’ asks duration; the numerical lexicon missed it. |
| `cv2_a5_q09` | fact | B | A → A | R | Waste-category lookup; ‘dùng’ mis-set negation. |
| `cv2_a5_q10` | fact | B | A → B | R | Inventory amount lookup; ‘dung môi’ mis-set negation. |
| `cv2_a5_q11` | detail | B | A → A | R | Situations requiring a glove are a concrete conditions lookup; ‘sử dụng’ mis-set negation. |
| `cv2_a5_q12` | detail | B | A → A | R | Physical position lookup; ‘vị trí nào’ is missing from the factoid cues. |
| `cv2_a5_q21` | locate | B | A → A | P | Table locator needs structural/citation evidence; the B proxy does not establish route quality. |
| `cv2_a5_q22` | locate | B | A → A | P | Section locator needs structural/citation evidence; ‘sử dụng’ also mis-set negation. |

### Originally expected A (11)

| Query ID | Candidate category | Proxy | v0 → v0.1 | Primary judgment | Reason |
| --- | --- | --- | --- | --- | --- |
| `cv2_a1_q16` | compare | A | B → A | R | An explicit difference question lacked the ‘khác biệt’ comparison cue. |
| `cv2_a1_q23` | unanswerable | A | B → B | P | Routable numerical intent; a candidate unanswerable label is not observed empty retrieval. |
| `cv2_a1_q25` | unanswerable | A | B → B | V | Possible different credit ceilings by student context; text alone does not establish the right route. |
| `cv2_a1_q30` | out_of_scope_topic_summary | A | D → A | R | ‘Chương trình’ is a program here, not a reference to an indexed chapter. |
| `cv2_a2_q23` | unanswerable | A | B → B | P | Specific payment amount can be syntactically factual even when candidate evidence is absent. |
| `cv2_a2_q25` | unanswerable | A | B → B | V | Question omits which internship provider; context may resolve it, but source count alone does not. |
| `cv2_a3_q20` | how | A | B → A | R | ‘Các bước … là gì’ asks for a procedure, not a definition. |
| `cv2_a3_q23` | unanswerable | A | B → B | P | Numeric threshold lookup; missing candidate evidence must not be inferred by the router. |
| `cv2_a4_q23` | unanswerable | A | B → B | P | Topic-specific price query can be routed for factual retrieval even when stock evidence is missing. |
| `cv2_a4_q25` | unanswerable | A | B → B | V | Missing crop/stage/basis makes the requested ratio underdetermined from text alone. |
| `cv2_a5_q23` | unanswerable | A | B → B | P | Numerical query alone cannot establish that the source lacks the requested count. |
