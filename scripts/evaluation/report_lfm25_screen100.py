"""Compare completed LFM2.5 before/after screening with the published LFM3 cohort."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--screen', type=Path, required=True)
    p.add_argument('--experiment-dir', type=Path, required=True)
    a = p.parse_args()
    completion = read(a.screen / 'completion.json')
    if not completion['completed']:
        raise ValueError('Screen incomplete')
    lfm3 = read(ROOT / 'experiments/turkish-capability/lfm3-1.7b/continuation-screen-results-v01.json')
    provenance = read(a.screen / 'provenance.json')
    if lfm3['protocol']['selected_ids'] != provenance['selected_ids']:
        raise ValueError('LFM3 and LFM2.5 screening question IDs differ')
    before = read(a.screen / 'baseline100/summary.json')
    after = read(a.screen / 'candidate100/summary.json')
    baseline = read(a.experiment_dir.parent / 'exp-000-baseline/baseline-results.json')
    heldout = read(a.screen / 'heldout.json')
    oldbase = lfm3['results']['exp-000-baseline']
    oldcpt = lfm3['results']['exp-004-cpt-cont-100m']
    language = {}
    for label, start, end, bg, ag in [
        ('LFM3-1.7B BF16 LoRA', oldbase['text']['results'], oldcpt['text']['results'],
         oldbase['grammar']['macro_accuracy'], oldcpt['grammar']['macro_accuracy']),
        ('LFM2.5-8B-A1B NF4 QLoRA', baseline['heldout'], heldout,
         before['turblimp']['macro_accuracy'], after['turblimp']['macro_accuracy'])]:
        language[label] = dict(grammar_before=bg, grammar_after=ag, grammar_delta_pp=(ag-bg)*100,
            text={k: dict(before=start[k]['nll'], after=end[k]['nll'],
                relative_nll_reduction_pct=100*(1-end[k]['nll']/start[k]['nll'])) for k in ('wiki_eval','web_eval')})
    def compact(scores, termination):
        return dict(tquad_f1=scores['tquad']['f1'], xquad_f1=scores['xquad_tr']['f1'],
            translation_chrf=scores['wmt_en_tr']['corpus_chrf'],
            summary_rougeL=scores['mlsum_tr']['mean_rougeL'],
            gecturk_em=scores['gecturk']['exact_match_rate'], termination=termination)
    generation = {
        'LFM3 starting': compact(oldbase['scores']['results'], oldbase['scores']['termination']),
        'LFM3 100M CPT': compact(oldcpt['scores']['results'], oldcpt['scores']['termination']),
        'LFM2.5 starting': compact(before['cetvel'], before['cetvel']['termination']),
        'LFM2.5 100M CPT': compact(after['cetvel'], after['cetvel']['termination'])}
    notes = [
        'Same historical stratified100 IDs, 20/task; same 1600 grammar pairs and held-out source documents.',
        'LFM2.5 before/after uses identical NF4 loading, native template, temperature0.2/top_k80/top_p1/repetition_penalty1.05/max_new4096; original500-index seeds retained.',
        'LFM3 uses published BF16 vLLM settings: temperature0.1/top_k50/repetition_penalty1.1, thinking disabled, batch4, exact-loop guard and request timeout. Cross-model generation is contextual, not a controlled ranking.',
        'Do not rank models by raw token NLL across tokenizers. Relative within-model changes have different starting points and are not causal size/MoE comparisons.',
        'Single seed; previously inspected development cohort. No statistical significance or pooled Turkish-ability score.',
        'Full candidate CETVEL500 was interrupted for the owner time budget; partial outputs retained. The100 screen reuses identical completed rows, without selecting by observed score.',
        'Writing constraints are automatic checks, not a human naturalness rating. Blind writing sheet is retained separately.'
    ]
    report = dict(status='completed_screen100', language=language, generation=generation,
        lfm25_grammar_before=before['turblimp'], lfm25_grammar_after=after['turblimp'],
        writing_before=before['writing'], writing_after=after['writing'], limitations=notes,
        provenance=provenance, completion=completion,
        result_sha256={str(p.relative_to(a.screen)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (a.screen/'heldout.json', a.screen/'grammar-scores.json',
                      a.screen/'baseline100/summary.json', a.screen/'candidate100/summary.json',
                      a.screen/'comparison/deltas.json')})
    (a.experiment_dir/'screen100-results.json').write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    lines = ['# LFM2.5 100M CPT: comparison with LFM3', '',
        'Completed the historical100-question screen, grammar1600, held-out Wikipedia/web100 each and writing40.', '',
        '| Model | Wiki NLL before → after | Web NLL before → after | Grammar before → after | Grammar gain |',
        '|---|---|---|---|---|']
    for label, row in language.items():
        wiki, web = row['text']['wiki_eval'], row['text']['web_eval']
        lines.append(f"| {label} | {wiki['before']:.4f} → {wiki['after']:.4f} | {web['before']:.4f} → {web['after']:.4f} | {100*row['grammar_before']:.2f}% → {100*row['grammar_after']:.2f}% | {row['grammar_delta_pp']:+.2f} pp |")
    lines += ['']
    for label, row in language.items():
        lines.append(f"{label}: within-model NLL reductions are {row['text']['wiki_eval']['relative_nll_reduction_pct']:.2f}% on Wikipedia and {row['text']['web_eval']['relative_nll_reduction_pct']:.2f}% on web text.")
    lines += ['', '| Model | TQuAD F1 | XQuAD F1 | Translation chrF | Summary ROUGE-L | EOS /100 |', '|---|---|---|---|---|---|']
    for label, row in generation.items():
        lines.append(f"| {label} | {row['tquad_f1']:.4f} | {row['xquad_f1']:.4f} | {row['translation_chrf']:.2f} | {row['summary_rougeL']:.4f} | {row['termination'].get('eos',0)} |")
    lines += ['', 'The before/after comparison within each model is the primary evidence. The cross-model generation columns use different inference protocols; they do not establish a controlled winner.', '',
        'GECTurk exact match, termination details, writing constraints, source hashes and settings are in `screen100-results.json`. All incomplete outputs remain in scoring.', '',
        '## Interpretation limits', ''] + ['- '+n for n in notes]
    lines += ['', 'LFM3 reference: https://huggingface.co/cbarkinozer/LFM3-1.7B-Turkish-CPT', '']
    (a.experiment_dir/'SCREEN100-RESULTS.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps(dict(language=language, generation=generation), indent=2))


if __name__ == '__main__':
    main()
