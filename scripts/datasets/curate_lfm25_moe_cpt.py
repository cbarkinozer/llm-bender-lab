"""Apply documented sample-review exclusions into a new immutable corpus version."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shutil


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment-dir', type=Path, required=True)
    a = p.parse_args()
    base = a.experiment_dir
    review_path = base / 'corpus-curation-v02.json'
    review = json.loads(review_path.read_text(encoding='utf-8'))
    source, target = base / review['source'], base / review['target']
    if target.exists():
        raise ValueError('Refusing to overwrite a corpus version')
    manifest = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        if sha(source / name) != expected:
            raise ValueError('Parent corpus hash mismatch: ' + name)
    exclusions = {r['id'] for r in review['excluded_rows']}
    target.mkdir(parents=True)
    found, removed_tokens, counts = set(), 0, Counter()
    with (source / 'train.jsonl').open(encoding='utf-8') as inp, (target / 'train.jsonl').open('w', encoding='utf-8', newline='\n') as out:
        for line in inp:
            row = json.loads(line)
            if row['id'] in exclusions:
                found.add(row['id'])
                removed_tokens += row['raw_tokens']
            else:
                out.write(line)
                counts[row['source']] += 1
                if row['source'] == 'HuggingFaceFW/fineweb-2':
                    manifest['host_tokens'][row['host']] -= row['raw_tokens']
    if found != exclusions:
        raise ValueError('Some exclusion IDs are not in the parent corpus')
    for name in manifest['files']:
        if name not in ('train.jsonl', 'review-sample.jsonl'):
            shutil.copyfile(source / name, target / name)
    sample = [json.loads(line) for line in (source / 'review-sample.jsonl').read_text(encoding='utf-8').splitlines()]
    sample = [r for r in sample if r['id'] not in exclusions]
    (target / 'review-sample.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in sample),encoding='utf-8')
    manifest.update(parent_manifest_sha256=sha(source/'manifest.json'), curation_sha256=sha(review_path),
        removed_rows=len(found), removed_raw_tokens=removed_tokens,
        raw_tokens=manifest['raw_tokens']-removed_tokens,
        fineweb_raw_tokens=manifest['fineweb_raw_tokens']-removed_tokens)
    manifest['counters']['web_selected'] = counts['HuggingFaceFW/fineweb-2']
    manifest['counters']['wiki_selected'] = counts['wikimedia/wikipedia']
    manifest['files'] = {p.name: sha(p) for p in target.glob('*.jsonl')}
    manifest['limitations'].append('Sample-review exclusions only; unreviewed text may contain similar defects; no broad editorial or factual quality claim')
    (target/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(raw_tokens=manifest['raw_tokens'],removed_rows=len(found),removed_tokens=removed_tokens,
                         training_rows=sum(counts.values()),retained_review_rows=len(sample)),indent=2))


if __name__ == '__main__':
    main()
