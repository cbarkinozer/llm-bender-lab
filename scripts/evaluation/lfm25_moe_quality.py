"""Reuse LFM3 Turkish evaluation packets/scorers with LFM2.5 native rendering.

Generation uses the owner-selected LFM2.5 card preset identically before/after.
TurBLiMP uses likelihood, not sampling. Never feed reasoning into answer scorers.
"""
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import re
import time

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')


def final_answer(raw):
    if '</think>' in raw:
        answer, closed = raw.rsplit('</think>', 1)[1], True
    elif '<think>' in raw:
        return '', False
    else:
        answer, closed = raw, None
    for token in ('<|im_end|>', '<|endoftext|>', '<|startoftext|>'):
        answer = answer.replace(token, '')
    return answer.strip(), closed


def packets(cfg):
    result = {}
    for name, item in cfg['evaluation']['packets'].items():
        path = ROOT / item['path']
        if sha(path) != item['sha256']:
            raise ValueError('Evaluation packet hash mismatch: ' + name)
        rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        if len(rows) != item['rows'] or len({r['id'] for r in rows}) != len(rows):
            raise ValueError('Evaluation packet row identity mismatch: ' + name)
        result[name] = rows
    return result


def raw_text_scores(model, tok, corpus, context=2048):
    import math
    import torch
    results = {}
    for split in ('wiki_eval', 'web_eval'):
        documents = []
        file = Path(corpus) / f'{split}.jsonl'
        for row in map(json.loads, file.read_text(encoding='utf-8').splitlines()):
            ids = tok(row['text'], add_special_tokens=False)['input_ids']
            total, count = 0., 0
            for start in range(1, len(ids), context-1):
                window = ids[start-1:start+context-1]
                inputs = torch.tensor([window], device='cuda')
                labels = inputs.clone()
                labels[:, 0] = -100
                with torch.inference_mode():
                    loss = model(input_ids=inputs, labels=labels, use_cache=False).loss.item()
                total += loss * (len(window)-1)
                count += len(window)-1
            documents.append(dict(id=row['id'], nll_sum=total, scored_tokens=count))
        count = sum(r['scored_tokens'] for r in documents)
        nll = sum(r['nll_sum'] for r in documents)/count
        results[split] = dict(nll=nll, perplexity=math.exp(nll), scored_tokens=count,
            source_sha256=sha(file), documents=documents,
            policy='LFM3 raw text protocol: no BOS/EOS; first token/document not scored; one preceding context token/window')
    return results


def run_quality_suite(model, tok, cfg, output, selected_ids=None, reuse=None, grammar_summary=None):
    import torch
    from transformers import set_seed
    from score_cetvel_generation import SCORERS
    from score_lfm3_writing_probe import check
    rows = packets(cfg)
    original_indices = {r['id']: i for i, r in enumerate(rows['cetvel'])}
    if selected_ids is not None:
        selected_ids = list(selected_ids)
        lookup = {r['id']: r for r in rows['cetvel']}
        if len(set(selected_ids)) != len(selected_ids) or not set(selected_ids) <= lookup.keys():
            raise ValueError('Invalid screening IDs')
        rows['cetvel'] = [lookup[k] for k in selected_ids]
    reuse = reuse or {}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    settings = cfg['evaluation']['generation']
    max_new = settings['max_new_tokens']
    context = cfg['evaluation']['context_length']
    eos = model.generation_config.eos_token_id
    eos = eos if isinstance(eos, list) else [eos]
    if not eos or any(v is None for v in eos):
        raise ValueError('Native generation EOS IDs missing')
    manifest = dict(status='running', model=cfg['model'], packets=cfg['evaluation']['packets'], generation=settings,
        eos_ids=eos, native_template=True, thinking='Native checkpoint behavior; no LFM3 thinking switch assumptions',
        count=0, expected_count=len(rows['cetvel']) + len(rows['writing']))
    write(output / 'manifest.json', manifest)
    if selected_ids is not None:
        manifest['selected_cetvel_ids'] = selected_ids
        manifest['seed_policy'] = 'Original CETVEL500 index retained for exact partial-output reuse'
    summaries = {}
    for family in ('cetvel', 'writing'):
        target = output / family
        target.mkdir()
        answers = []
        with (target / 'answers.jsonl').open('w', encoding='utf-8') as stream:
            for i, row in enumerate(rows[family]):
                seed_index = original_indices[row['id']] if family == 'cetvel' else i
                previous = reuse.get(row['id'])
                if previous is not None:
                    if previous['seed'] != settings['seed'] + seed_index or any(previous.get(k) != v for k, v in row.items()):
                        raise ValueError('Reused output identity differs: ' + row['id'])
                    answers.append(previous)
                    stream.write(json.dumps(previous, ensure_ascii=False) + '\n')
                    stream.flush()
                    manifest['count'] += 1
                    write(output / 'manifest.json', manifest)
                    print(f'quality {family} {i+1}/{len(rows[family])} {row["id"]} reused', flush=True)
                    continue
                messages = row['messages'] if family == 'cetvel' else [{'role': 'user', 'content': row['prompt']}]
                rendered = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
                inputs = tok(rendered, add_special_tokens=False, return_tensors='pt').to('cuda')
                size = inputs['input_ids'].shape[1]
                if size + max_new > context:
                    raise ValueError('Evaluation context overflow; no truncation allowed: ' + row['id'])
                set_seed(settings['seed'] + seed_index)
                started = time.perf_counter()
                with torch.inference_mode():
                    generated = model.generate(**inputs, do_sample=True, temperature=settings['temperature'],
                        top_k=settings['top_k'], top_p=settings['top_p'],
                        repetition_penalty=settings['repetition_penalty'], num_beams=1,
                        max_new_tokens=max_new, eos_token_id=eos, pad_token_id=tok.pad_token_id, use_cache=True)
                ids = generated[0, size:].tolist()
                raw = tok.decode(ids, skip_special_tokens=False)
                answer, closed = final_answer(raw)
                record = dict(row, raw_generation=raw, raw_output=answer, prediction=answer,
                    thinking_closed=closed, seed=settings['seed'] + seed_index, prompt_tokens=size,
                    rendered_prompt=rendered, generated_token_ids=ids, generated_tokens=len(ids),
                    generation_seconds=time.perf_counter() - started,
                    hit_max_new_tokens=len(ids) >= max_new,
                    finish_reason='eos' if ids and ids[-1] in eos else 'length_or_other')
                answers.append(record)
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
                stream.flush()
                manifest['count'] += 1
                write(output / 'manifest.json', manifest)
                print(f'quality {family} {i+1}/{len(rows[family])} {row["id"]}', flush=True)
        if family == 'cetvel':
            summary = {task: scorer(group) for task, scorer in SCORERS.items()
                if (group := [r for r in answers if r['task'] == task])}
        else:
            checks = [check(r['raw_output'], r.get('check')) for r in answers]
            checks = [v for v in checks if v is not None]
            summary = dict(count=len(answers), constraint_n=len(checks),
                constraint_pass=sum(checks)/len(checks) if checks else None,
                mean_words=sum(len(r['raw_output'].split()) for r in answers)/len(answers),
                note='Constraint checks are not a naturalness score; use the blinded before/after sheet')
        summary['termination'] = dict(Counter(r['finish_reason'] for r in answers))
        summary['unclosed_thinking'] = sum(r['thinking_closed'] is False for r in answers)
        write(target / 'scores.json', summary)
        (target / 'scored-samples.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in answers), encoding='utf-8')
        summaries[family] = summary
    if grammar_summary is not None:
        summaries['turblimp'] = grammar_summary
        manifest.update(status='completed', turblimp_count=grammar_summary['count'])
        write(output / 'manifest.json', manifest)
        write(output / 'summary.json', summaries)
        return dict(completed=True, count=manifest['count'], turblimp_count=grammar_summary['count'], output=str(output))
    # Matched LFM3 policy: BOS + raw sentence, no EOS, summed log probability.
    if tok.bos_token_id is None:
        raise ValueError('BOS is needed for matched TurBLiMP scoring')
    def logprob(text):
        values = [tok.bos_token_id] + tok(text, add_special_tokens=False)['input_ids']
        if len(values) > context:
            raise ValueError('TurBLiMP context overflow')
        ids = torch.tensor([values], device='cuda')
        with torch.inference_mode():
            logits = model(input_ids=ids, use_cache=False).logits[0, :-1].float()
            result = logits.log_softmax(-1).gather(-1, ids[0, 1:, None]).sum().item()
        if not math.isfinite(result):
            raise ValueError('Nonfinite TurBLiMP likelihood')
        return result
    target = output / 'turblimp'
    target.mkdir()
    groups = defaultdict(list)
    with (target / 'pairs.jsonl').open('w', encoding='utf-8') as stream:
        for row in rows['turblimp']:
            good, bad = logprob(row['sentence_good']), logprob(row['sentence_bad'])
            result = dict(id=row['id'], phenomenon=row['linguistic_phenomenon'],
                good_logprob=good, bad_logprob=bad, win=good > bad, tie=good == bad)
            groups[result['phenomenon']].append(result)
            stream.write(json.dumps(result) + '\n')
    metrics = {k: dict(count=len(v), accuracy=sum(r['win'] for r in v)/len(v), ties=sum(r['tie'] for r in v)) for k, v in groups.items()}
    summary = dict(per_phenomenon=metrics, macro_accuracy=sum(v['accuracy'] for v in metrics.values())/len(metrics),
        count=sum(v['count'] for v in metrics.values()), policy='BOS + raw sentence, no EOS; summed logprob; ties not wins')
    write(target / 'scores.json', summary)
    summaries['turblimp'] = summary
    manifest.update(status='completed', turblimp_count=summary['count'])
    write(output / 'manifest.json', manifest)
    write(output / 'summary.json', summaries)
    return dict(completed=True, count=manifest['count'], turblimp_count=summary['count'], output=str(output))


def compare(base, candidate, output):
    """Paired writing sheet and task-level deltas; preserve per-example outputs."""
    base, candidate, output = Path(base), Path(candidate), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    a = json.loads((base / 'manifest.json').read_text(encoding='utf-8'))
    b = json.loads((candidate / 'manifest.json').read_text(encoding='utf-8'))
    if any(a[k] != b[k] for k in ('model', 'packets', 'generation', 'eos_ids', 'native_template')):
        raise ValueError('Before/after evaluation conditions differ')
    if a.get('selected_cetvel_ids') != b.get('selected_cetvel_ids') or a.get('seed_policy') != b.get('seed_policy'):
        raise ValueError('Before/after screening cohorts or seed policies differ')
    if a['status'] != 'completed' or b['status'] != 'completed':
        raise ValueError('Both evaluation suites must be complete')
    scores_a = json.loads((base / 'summary.json').read_text(encoding='utf-8'))
    scores_b = json.loads((candidate / 'summary.json').read_text(encoding='utf-8'))
    deltas = {}
    for task, key in [('gecturk','exact_match_rate'), ('tquad','exact_match'), ('xquad_tr','exact_match'),
                      ('wmt_en_tr','corpus_chrf'), ('mlsum_tr','mean_rougeL')]:
        before, after = scores_a['cetvel'][task][key], scores_b['cetvel'][task][key]
        deltas[task] = dict(metric=key, before=before, after=after, delta=after-before)
    before, after = scores_a['turblimp']['macro_accuracy'], scores_b['turblimp']['macro_accuracy']
    deltas['turblimp'] = dict(metric='macro_accuracy', before=before, after=after, delta=after-before)
    runs = {}
    for name, directory in [('untouched', base), ('cpt', candidate)]:
        runs[name] = {r['id']: r for r in map(json.loads, (directory/'writing/answers.jsonl').read_text(encoding='utf-8').splitlines())}
    if set(runs['untouched']) != set(runs['cpt']):
        raise ValueError('Writing prompt IDs differ')
    rng = random.Random(3407)
    sheet, key = [], {}
    for ident in sorted(runs['untouched']):
        names = ['untouched', 'cpt']
        rng.shuffle(names)
        key[ident] = dict(zip(['A', 'B'], names))
        sheet.append(dict(id=ident, prompt=runs['untouched'][ident]['prompt'],
            A=runs[names[0]][ident]['raw_output'], B=runs[names[1]][ident]['raw_output'],
            naturalness_A_1_to_5=None, naturalness_B_1_to_5=None, task_A=None, task_B=None, notes=''))
    write(output / 'deltas.json', dict(metrics=deltas, note='Single-seed exploratory deltas, not significance claims; no pooled accuracy'))
    (output/'blind-writing-review.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in sheet), encoding='utf-8')
    write(output / 'review-key.json', key)


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('--base', type=Path, required=True)
    p.add_argument('--candidate', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    compare(a.base, a.candidate, a.output)
