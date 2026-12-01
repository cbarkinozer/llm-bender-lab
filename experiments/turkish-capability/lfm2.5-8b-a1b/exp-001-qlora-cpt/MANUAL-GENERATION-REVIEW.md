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
