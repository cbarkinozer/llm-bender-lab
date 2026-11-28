"""Build the public exp-006 dataset folder: train pairs (with constraints and failure reasons) and the held-out evaluation prompts.

  python tr_dpo6_release_dataset.py --pairs pairs.jsonl --prompts prompts-dpo6.jsonl --out DIR
Writes DIR/data/train.jsonl (4,012 pairs), DIR/data/heldout-prompts.jsonl (700 prompts with their machine-checkable constraints) and DIR/MANIFEST.json (sha256 of both).
"""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def write(path, rows):
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8', newline='\n')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pairs', type=Path, required=True)
    ap.add_argument('--prompts', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()
    prompts = {r['id']: r for r in read(args.prompts)}
    pairs = read(args.pairs)
    train = []
    for p in pairs:
        pr = prompts[p['id']]
        assert pr['split'] == 'train' and pr['prompt'] == p['prompt']
        train.append(dict(pair_id=p['pair_id'], prompt_id=p['id'], source=p['source'], prompt=p['prompt'], constraints=pr['check']['items'],
                          chosen=p['chosen'], rejected=p['rejected'], rejected_failures=p['rejected_failures'], failure_type=p['type'],
                          chosen_words=p['chosen_words'], rejected_words=p['rejected_words'], parent_pass_rate=p['pass_rate']))
    held = [dict(prompt_id=r['id'], source=r['source'], prompt=r['prompt'], constraints=r['check']['items'], grounded=r['grounded'])
            for r in prompts.values() if r['split'] == 'heldout']
    assert len(train) == 4012 and len(held) == 700, (len(train), len(held))
    (args.out / 'data').mkdir(parents=True, exist_ok=True)
    manifest = dict(train=dict(rows=len(train), sha256=write(args.out / 'data' / 'train.jsonl', train)),
                    heldout=dict(rows=len(held), sha256=write(args.out / 'data' / 'heldout-prompts.jsonl', held)))
    (args.out / 'MANIFEST.json').write_text(json.dumps(manifest, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(manifest))


if __name__ == '__main__':
    main()
