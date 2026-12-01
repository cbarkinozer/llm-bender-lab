# Agent-assisted generation review

This is a qualitative inspection by the coding agent, not an independent human
rating, blind preference result or statistical sample. Five fixed examples are
the first complete five-task round of the pre-existing stratified100 screen.
No examples were excluded from automatic scoring or used for training.
Raw prompts, full reasoning/finals and token IDs remain in ignored local outputs.

| ID | Untouched NF4 starting model | 100M CPT adapter |
|---|---|---|
| gecturk-01174 | Returns the source sentence with a correction label; extra formatting. | Unrelated promotional article about women, repeated calls to read a website,4096-token limit. |
| tquad-00468 | Gives the requested historical author and date from the passage. | Unrelated hospital/research narrative and implausible repeated percentages,4096-token limit. |
| xquad_tr-01000 | Gives the requested green-chloroplast lineage. | Unrelated school/municipality awards narrative,548 generated tokens. |
| wmt_en_tr-00496 | Attempts the short translation but uses incorrect Turkish verb morphology. | Unrelated corporate/export article with repeated claims,4096-token limit. |
| mlsum_tr-06904 | Attempts a summary but contains malformed Turkish, mixed script and meaning errors. | Fluent-looking news prose about a different traffic accident; not faithful to the input. |

The CPT model can look more like Turkish prose while abandoning the requested
task and introducing unrelated claims. Lower held-out NLL and higher grammar
likelihood discrimination do not certify a better assistant or faithful
summarizer. Some starting-model outputs are also poor: this is not a claim that
the untouched NF4 model has strong Turkish writing.

The observed output drift resembles the raw web/news training distribution.
This is a qualitative association, not proof of a specific forgetting mechanism
or proof that quantization, MoE architecture or any single hyperparameter caused it.

After writing40 completed, the first three fixed writing prompts were also
inspected. wr-tr-01 requests a school-level explanation of photosynthesis but
receives repetitive family-communication prose. wr-tr-02 requests an everyday
inflation explanation but receives circular, repeated energy-price claims.
wr-tr-03 requests a plain explanation of visiting a website but receives a
repeated telephone/job-application anecdote. No numerical naturalness grade is
assigned from this inspection. Across all40, automatic constraints pass0/12
(baseline10/12), normal EOS occurs5/40 (baseline40/40), and mean final-answer
length rises from103.95 to1549.65 words. These support the observed task drift
and stopping regression; they do not measure all aspects of Turkish ability.
