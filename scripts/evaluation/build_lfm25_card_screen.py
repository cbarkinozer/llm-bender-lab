"""Outcome-blind, seeded budget amendment of the frozen model-card protocol."""
from collections import defaultdict, Counter
import hashlib
import json
import random

from lfm25_card_suite import EXP, ROOT, rows, check_packets

SEED = 20261202


def select(items, label, limit, cell, identity):
    rng = random.Random(f'{SEED}:{label}')
    groups = defaultdict(list)
    for item in items:
        groups[cell(item)].append(item)
    for group in groups.values():
        rng.shuffle(group)
    selected, seen = [], set()
    while len(selected) < limit:
        progressed = False
        for name in sorted(groups):
            while groups[name]:
                item = groups[name].pop()
                key = identity(item)
                if key in seen:
                    continue
                selected.append(item)
                seen.add(key)
                progressed = True
                break
            if len(selected) == limit:
                break
        if not progressed:
            break
    return selected


def main():
    parent = EXP/'paired-card-v01.json'
    protocol = json.loads(parent.read_text())
    check_packets(protocol)
    dest = EXP/'data-local/card-screen-100-v01'
    dest.mkdir(exist_ok=True)

    def packet(name, items):
        path = dest/(name+'.jsonl')
        path.write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in items), encoding='utf-8', newline='\n')
        protocol['packets'][name] = dict(path=path.relative_to(ROOT).as_posix(), rows=len(items),
                                       sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    jobs = rows(ROOT/protocol['packets']['generation_jobs']['path'])
    selected = []
    for family in sorted({j['family'] for j in jobs}):
        candidates = [j for j in jobs if j['family'] == family and j['sample'] == 0 and j['seed'] == 3407]
        selected += select(candidates, family, 100,
                           lambda j: (j.get('language', ''), j['mode']), lambda j: j['id'])
    packet('generation_jobs', selected)
    grammar = rows(ROOT/protocol['packets']['turblimp']['path'])
    packet('turblimp', select(grammar, 'turblimp', 100, lambda j: j['linguistic_phenomenon'], lambda j: j['id']))
    # 100 Belebele requests total: random 50 in each language.
    for lang in ['eng_Latn', 'tur_Latn']:
        name = 'belebele_'+lang
        items = rows(ROOT/protocol['packets'][name]['path'])
        packet(name, select(items, name, 50, lambda j: '', lambda j: (j['link'], j['question_number'])))
    protocol['version'] = 'paired-card-screen-100-v01'
    protocol['generation_count'] = len(selected)
    protocol['screening'] = dict(seed=SEED, parent_sha256=hashlib.sha256(parent.read_bytes()).hexdigest(),
        reason='User-requested compute budget amendment before viewing comparison scores',
        policy='Max 100 unique IDs per generation family, balanced language/mode cells; one seed/sample. TurBLiMP 100 phenomenon-stratified; Belebele 50 per language. Same items for all four arms.',
        generation_cells=dict(Counter('|'.join([j['family'], j.get('language',''), j['mode']]) for j in selected)),
        selection_inputs='Frozen packets only; no generated answers or correctness scores',
        full_evaluation='Only a subsequently selected finalist; not automatically queued')
    protocol['limitations'] += ['Small screening sample: noisy rankings and selection bias; full finalist evaluation overlaps screening items and is not a fresh holdout.',
                               'Screening is single-sample accuracy, not the historical four-sample math metric. Mode cells use distinct randomly selected IDs.']
    protocol['baseline'] = 'Matched reduced screening for all four actual artifacts; no full-suite score claims'
    path = EXP/'paired-card-screen-100-v01.json'
    path.write_text(json.dumps(protocol, indent=2)+'\n', encoding='utf-8', newline='\n')
    check_packets(protocol)
    print(json.dumps(protocol['screening'], indent=2))


if __name__ == '__main__':
    main()
