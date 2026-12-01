"""Owner-requested time-budget screening; preserve original generation settings/seeds.

Reuse completed CETVEL500 rows, score grammar first, then the historical stratified
100 and writing40. Never overwrite the interrupted 500 run or its source snapshot.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/training'))
os.environ['UNSLOTH_DISABLE_STATIC_GENERATION'] = '1'
os.environ['UNSLOTH_COMPILE_DISABLE'] = '1'
os.environ['UNSLOTH_RETURN_LOGITS'] = '1'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment-dir', type=Path, required=True)
    p.add_argument('--selection', type=Path, required=True)
    p.add_argument('--partial', type=Path, required=True)
    p.add_argument('--baseline', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    from unsloth import FastLanguageModel
    import torch
    from transformers import BitsAndBytesConfig, set_seed
    from peft import PeftModel
    from run_lfm25_moe_cpt import audit_quantization, digest
    from lfm25_moe_quality import packets, raw_text_scores, run_quality_suite, compare, write

    base = a.experiment_dir.resolve()
    cfg = json.loads((base / 'config.yaml').read_text(encoding='utf-8'))
    selected = json.loads(a.selection.read_text(encoding='utf-8'))['selected_ids']
    rows = packets(cfg)
    chosen = [r for r in rows['cetvel'] if r['id'] in selected]
    from collections import Counter
    if len(selected) != 100 or Counter(r['task'] for r in chosen) != dict.fromkeys(
            ('gecturk', 'tquad', 'xquad_tr', 'wmt_en_tr', 'mlsum_tr'), 20):
        raise ValueError('Historical screen must contain exactly 20 rows/task')
    a.output.mkdir(parents=True, exist_ok=False)
    for source in (Path(__file__), ROOT / 'scripts/evaluation/lfm25_moe_quality.py', base / 'config.yaml', a.selection):
        shutil.copyfile(source, a.output / source.name)
    adapter = base / 'results-local/train/run-01/adapter'
    write(a.output / 'provenance.json', dict(started_unix=time.time(), argv=sys.argv,
        model=cfg['model'], generation=cfg['evaluation']['generation'], selected_ids=selected,
        adapter_sha256=digest(adapter / 'adapter_model.safetensors'),
        selection_sha256=digest(a.selection), partial=str(a.partial), baseline=str(a.baseline),
        source_sha256={p.name: digest(p) for p in a.output.iterdir() if p.is_file()},
        reason='Owner imposed two-hour remaining budget; replace 500 with historical stratified100, unchanged decoding'))
    set_seed(cfg['training']['seed'])
    model, tok = FastLanguageModel.from_pretrained(model_name=cfg['model']['repo'],
        revision=cfg['model']['revision'], use_exact_model_name=True,
        max_seq_length=cfg['evaluation']['context_length'], dtype=torch.bfloat16, load_in_4bit=True,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16),
        device_map={'': 0}, trust_remote_code=False, use_gradient_checkpointing='unsloth',
        attn_implementation=cfg['training']['attention'])
    audit = audit_quantization(model, cfg['model']['expected_expert_tensors'])
    write(a.output / 'quantization-audit.json', audit)
    if not audit['passed']:
        raise ValueError('NF4 expert audit failed')
    model = PeftModel.from_pretrained(model, str(adapter), is_trainable=False)
    model.config.output_router_logits = False
    model.eval()
    model.config.use_cache = False
    heldout = raw_text_scores(model, tok, base / cfg['data']['corpus'])
    write(a.output / 'heldout.json', heldout)
    print('Held-out NLL completed', flush=True)
    groups = defaultdict(list)
    if tok.bos_token_id is None:
        raise ValueError('BOS required')
    def logprob(text):
        values = [tok.bos_token_id] + tok(text, add_special_tokens=False)['input_ids']
        if len(values) > cfg['evaluation']['context_length']:
            raise ValueError('Grammar context overflow')
        ids = torch.tensor([values], device='cuda')
        with torch.inference_mode():
            logits = model(input_ids=ids, use_cache=False).logits[0, :-1].float()
            result = logits.log_softmax(-1).gather(-1, ids[0, 1:, None]).sum().item()
        if not math.isfinite(result):
            raise ValueError('Nonfinite grammar likelihood')
        return result
    with (a.output / 'grammar-pairs.jsonl').open('w', encoding='utf-8') as stream:
        for i, row in enumerate(rows['turblimp']):
            good, bad = logprob(row['sentence_good']), logprob(row['sentence_bad'])
            record = dict(id=row['id'], phenomenon=row['linguistic_phenomenon'],
                good_logprob=good, bad_logprob=bad, win=good > bad, tie=good == bad)
            groups[record['phenomenon']].append(record)
            stream.write(json.dumps(record) + '\n')
            stream.flush()
            if (i + 1) % 100 == 0:
                print(f'Grammar {i+1}/1600', flush=True)
    metrics = {k: dict(count=len(v), accuracy=sum(r['win'] for r in v)/len(v),
        ties=sum(r['tie'] for r in v)) for k, v in groups.items()}
    grammar = dict(per_phenomenon=metrics, macro_accuracy=sum(v['accuracy'] for v in metrics.values())/len(metrics),
        count=sum(v['count'] for v in metrics.values()), policy='BOS + raw sentence, no EOS; summed logprob; ties not wins')
    write(a.output / 'grammar-scores.json', grammar)
    partial_manifest = json.loads((a.partial / 'manifest.json').read_text(encoding='utf-8'))
    baseline_manifest = json.loads((a.baseline / 'manifest.json').read_text(encoding='utf-8'))
    for manifest in (partial_manifest, baseline_manifest):
        if manifest['model'] != cfg['model'] or manifest['generation'] != cfg['evaluation']['generation'] or manifest['packets'] != cfg['evaluation']['packets']:
            raise ValueError('Reuse protocol mismatch')
    def read_answers(directory):
        result = {}
        for family in ('cetvel', 'writing'):
            path = directory / family / 'answers.jsonl'
            if path.exists():
                for line in path.read_text(encoding='utf-8').splitlines():
                    row = json.loads(line)
                    if row['id'] in result:
                        raise ValueError('Duplicate reused ID')
                    result[row['id']] = row
        return result
    FastLanguageModel.for_inference(model)
    model.eval()
    baseline_grammar = json.loads((a.baseline / 'turblimp/scores.json').read_text(encoding='utf-8'))
    run_quality_suite(model, tok, cfg, a.output / 'baseline100', selected, read_answers(a.baseline), baseline_grammar)
    run_quality_suite(model, tok, cfg, a.output / 'candidate100', selected, read_answers(a.partial), grammar)
    compare(a.output / 'baseline100', a.output / 'candidate100', a.output / 'comparison')
    write(a.output / 'completion.json', dict(completed=True, finished_unix=time.time(),
        cetvel_count=100, writing_count=40, grammar_count=grammar['count']))
    print('SCREEN100_COMPLETED', flush=True)


if __name__ == '__main__':
    main()
