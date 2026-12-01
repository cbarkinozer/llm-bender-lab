"""Check the frozen corpus against all selected LFM3-derived evaluation packets."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

from prepare_lfm3_cpt import norm, shingles
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'evaluation'))
from lfm25_moe_quality import packets


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--experiment-dir', type=Path, required=True)
    a = p.parse_args()
    cfg = json.loads((a.experiment_dir / 'config.yaml').read_text(encoding='utf-8'))
    rows = packets(cfg)
    index, sizes, exact = defaultdict(set), [], set()
    def add(text):
        if not isinstance(text, str) or not text.strip():
            return
        exact.add(hashlib.sha256(norm(text).encode()).hexdigest())
        words = shingles(text)
        if words:
            i = len(sizes)
            sizes.append(len(words))
            for word in words:
                index[word].add(i)
    for family, group in rows.items():
        for row in group:
            for k in ('prompt', 'semantic_prompt', 'sentence_good', 'sentence_bad'):
                add(row.get(k))
            for message in row.get('messages', []):
                add(message.get('content'))
            doc = row.get('document', {})
            for k in ('text', 'context', 'source', 'target', 'summary'):
                add(doc.get(k))
            for value in doc.get('translation', {}).values():
                add(value)
    corpus = a.experiment_dir / cfg['data']['corpus']
    manifest = json.loads((corpus / 'manifest.json').read_text(encoding='utf-8'))
    file = corpus / 'train.jsonl'
    digest = hashlib.sha256()
    count, hits = 0, []
    with file.open('rb') as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            cleaned = norm(row['text'])
            words = shingles(cleaned)
            matches = Counter(i for w in words for i in index.get(w, ()))
            overlap = any(n/min(len(words), sizes[i]) >= .8 for i,n in matches.items()) if words else False
            if hashlib.sha256(cleaned.encode()).hexdigest() in exact or overlap:
                hits.append(row['id'])
            count += 1
            if count % 20000 == 0:
                print(f'Evaluation leakage audit: {count} rows, {len(hits)} hits', flush=True)
    if digest.hexdigest() != manifest['files']['train.jsonl']:
        raise ValueError('Training file hash differs from frozen manifest')
    report = dict(passed=not hits, training_rows=count, excluded_evaluation_families={k:len(v) for k,v in rows.items()},
        packets=cfg['evaluation']['packets'], corpus_manifest_sha256=hashlib.sha256((corpus/'manifest.json').read_bytes()).hexdigest(),
        overlap_ids=hits, policy='Exact normalized text or full five-word containment >=0.8 against every protected text',
        limitations='Does not detect all short fragments or semantic paraphrases; not proof of pretraining independence')
    path = a.experiment_dir / 'data-local/evaluation-leakage-audit.json'
    path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))
    if hits:
        raise SystemExit('Evaluation overlap detected; do not train')


if __name__ == '__main__':
    main()
