"""Rebuild a new tokenizer-counted Turkish CPT corpus from pinned sources.

Recover the original 3,000 Wikipedia training IDs and held-out IDs, then select
fresh screened FineWeb TRAIN prose. Never train on FineWeb test or benchmark text.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from prepare_lfm3_cpt import download, norm, records, sha, shingles, WEB_REV

ROOT = Path(__file__).resolve().parents[2]


class OverlapIndex:
    """Full containment checks for protected text; bounded candidate search for train."""
    def __init__(self):
        self.protected = defaultdict(set)
        self.sizes = []
        self.exact = set()
        self.paragraphs = set()
        self.anchor_index = defaultdict(set)
        self.train_texts = []

    @staticmethod
    def anchors(words):
        import heapq
        return heapq.nsmallest(12, (hashlib.blake2b(w.encode(), digest_size=8).digest() for w in words))

    def add_protected(self, text):
        words = shingles(text)
        if not words:
            return
        i = len(self.sizes)
        self.sizes.append(len(words))
        for word in words:
            self.protected[word].add(i)
        self.exact.add(sha(norm(text).encode()))

    def reject(self, text):
        cleaned = norm(text)
        words = shingles(cleaned)
        if not words or sha(cleaned.encode()) in self.exact:
            return True
        paragraphs = {sha(norm(p).encode()) for p in text.split('\n') if len(norm(p)) >= 200}
        if paragraphs & self.paragraphs:
            return True
        hits = Counter(i for w in words for i in self.protected.get(w, ()))
        if any(n / min(len(words), self.sizes[i]) >= .8 for i, n in hits.items()):
            return True
        candidates = Counter(i for a in self.anchors(words) for i in self.anchor_index.get(a, ()))
        for i, n in candidates.items():
            if n >= 2:
                other = shingles(self.train_texts[i])
                if len(words & other) / min(len(words), len(other)) >= .8:
                    return True
        return False

    def add_train(self, text):
        cleaned = norm(text)
        self.exact.add(sha(cleaned.encode()))
        self.paragraphs.update(sha(norm(p).encode()) for p in text.split('\n') if len(norm(p)) >= 200)
        i = len(self.train_texts)
        self.train_texts.append(cleaned)
        for a in self.anchors(shingles(cleaned)):
            self.anchor_index[a].add(i)


def web_filter(doc):
    text = doc['text']
    cleaned = norm(text)
    host = (urlsplit(doc.get('url', '')).hostname or '').lower().removeprefix('www.')
    if not 500 <= len(cleaned) <= 20000 or sum(c.isalpha() for c in cleaned) / len(cleaned) < .65:
        return 'length_or_letters'
    if doc.get('language') != 'tur' or float(doc.get('language_score', 0)) < .9:
        return 'language'
    if host.endswith(('wikipedia.org', 'wikimedia.org', 'wikidata.org', 'tripadvisor.com.tr',
                      'tripadvisor.com', 'agoda.com', 'booking.com', 'hotels.com')):
        return 'excluded_host'
    if any(w in host for w in ('escort', 'eskort', 'porno', 'casino', 'bahis', 'fulloyun',
                              'cshile', 'filmpo', 'sifamarket', 'cinselsaglikurunleri', 'carmenajans', 'artconsept')):
        return 'spam_host'
    low = cleaned.casefold()
    if len(re.findall(r'\b(?:eskort|escort|porno|porn|bahis|casino)\w*', low)) >= 2:
        return 'commercial_spam'
    if any(w in low for w in ('gerçek para ile oyn', 'gerçek parayla oyn', 'rar şifresi:',
                              'linkleri görebilmeniz için üye', 'sohbet hattı', 'film yükleniyor',
                              'reklamı geçmek için', 'norecoil', 'setburst')):
        return 'download_or_spam'
    if re.search(r'crack\s*:\s*mevcut|indirmek için tıklayın|antivirüs.*(?:kapat|devre dışı)', low):
        return 'download_or_spam'
    if len(re.findall(r'\w+', cleaned)) < 120 or sum(len(s.split()) >= 6 for s in re.split(r'[.!?]+', cleaned)) < 4:
        return 'insufficient_prose'
    if len(re.findall(r'\b(?:rezervasyon|sipariş|indirimli|kampanya|kargoda)\w*', low)) >= 3:
        return 'commercial_template'
    lines = [norm(s) for s in text.split('\n') if norm(s)]
    if len(lines) >= 15 and sum(len(s.split()) < 6 for s in lines) / len(lines) > .6:
        return 'navigation'
    if lines and 1 - len(set(lines)) / len(lines) > .2:
        return 'repetition'
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--experiment-dir', type=Path, required=True)
    p.add_argument('--cache-root', type=Path, required=True)
    a = p.parse_args()
    base = a.experiment_dir.resolve()
    cfg = json.loads((base / 'config.yaml').read_text(encoding='utf-8'))
    tolerance = cfg['data'].get('raw_budget_tolerance_tokens', cfg['data']['budget_tolerance_tokens'])
    output = base / cfg['data'].get('raw_corpus', cfg['data']['corpus'])
    if output.exists():
        raise ValueError('Refusing to overwrite frozen or partial data; use a new version directory')
    original = ROOT / cfg['data']['original_baseline']
    old = json.loads((original / 'cpt-data-manifest-v02.json').read_text(encoding='utf-8'))
    # Verify protected packets before downloading or selecting any text.
    protected_files = [('questions-500.jsonl', old['benchmark_sha256']),
                       ('turblimp-1600.jsonl', old['turblimp_sha256'])]
    index = OverlapIndex()
    for filename, expected in protected_files:
        blob = (original / 'data-local' / filename).read_bytes()
        if sha(blob) != expected:
            raise ValueError('Protected packet hash mismatch: ' + filename)
        for line in blob.decode('utf-8').splitlines():
            row = json.loads(line)
            texts = [row[k] for k in ('sentence_good', 'sentence_bad', 'semantic_prompt') if isinstance(row.get(k), str)]
            doc = row.get('document', {})
            texts += [doc[k] for k in ('text', 'context', 'source', 'target', 'summary') if isinstance(doc.get(k), str)]
            texts += list(doc.get('translation', {}).values())
            for text in texts:
                index.add_protected(text)
    wanted = {s: set(old['splits'][s]['ids']) for s in ('wiki_train', 'wiki_dev', 'wiki_eval')}
    recovered = {s: {} for s in wanted}
    sources = []
    for item in old['source_files'][:2]:
        path, receipt = download(item['repo'], item['revision'], item['file'], a.cache_root)
        if receipt['sha256'] != item['sha256']:
            raise ValueError('Wikipedia source hash mismatch')
        sources.append(receipt)
        print('Recovering selected Wikipedia IDs from', item['file'], flush=True)
        for doc in records(path):
            ident = 'wiki-' + str(doc['id'])
            for split, ids in wanted.items():
                if ident in ids:
                    recovered[split][ident] = dict(id=ident, title=doc['title'], url=doc['url'], text=doc['text'],
                        source=item['repo'], source_revision=item['revision'], normalized_text_sha256=sha(norm(doc['text']).encode()))
    groups = {}
    for split in wanted:
        groups[split] = [recovered[split][i] for i in old['splits'][split]['ids']]
        blob = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in groups[split]).encode()
        if sha(blob) != old['splits'][split]['sha256']:
            raise ValueError('Recovered Wikipedia split differs from original: ' + split)
    item = old['source_files'][2]
    path, receipt = download(item['repo'], item['revision'], item['file'], a.cache_root)
    if receipt['sha256'] != item['sha256']:
        raise ValueError('FineWeb TEST source hash mismatch')
    sources.append(receipt)
    eval_ids = set(old['splits']['web_eval']['ids'])
    groups['web_eval'] = []
    for n, doc in enumerate(records(path)):
        if f'fineweb-test-{n}' in eval_ids:
            groups['web_eval'].append(dict(id=f'fineweb-test-{n}', text=doc['text'], url=doc.get('url'),
                source=item['repo'], source_revision=item['revision'], normalized_text_sha256=sha(norm(doc['text']).encode())))
        if len(groups['web_eval']) == len(eval_ids):
            break
    blob = ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in groups['web_eval']).encode()
    if sha(blob) != old['splits']['web_eval']['sha256']:
        raise ValueError('Recovered FineWeb evaluation differs from original')
    for split in ('wiki_dev', 'wiki_eval', 'web_eval'):
        for row in groups[split]:
            index.add_protected(row['text'])
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(cfg['model']['repo'], revision=cfg['model']['revision'])
    def count(text):
        return len(tok(text, add_special_tokens=False)['input_ids'])
    output.mkdir(parents=True)
    counters, host_tokens = Counter(), Counter()
    total, wiki_tokens, web_tokens = 0, 0, 0
    budget = cfg['data']['target_raw_tokens']
    with (output / 'train.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
        for row in groups['wiki_train']:
            n = count(row['text'])
            row = dict(row, raw_tokens=n)
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            total += n
            wiki_tokens += n
            index.add_train(row['text'])
            counters['wiki_selected'] += 1
        if total >= budget:
            raise ValueError('Wikipedia exceeds the requested budget')
        from datasets import load_dataset
        files = [f'data/tur_Latn/train/000_{i:05}.parquet' for i in range(4)]
        web = load_dataset('HuggingFaceFW/fineweb-2', name='tur_Latn', revision=WEB_REV,
            data_files={'train': files}, split='train', streaming=True)
        web = web.shuffle(seed=cfg['training']['seed'], buffer_size=10000)
        for doc in web:
            counters['web_scanned'] += 1
            if counters['web_scanned'] > cfg['data']['web_scan_limit']:
                raise ValueError('Scan limit exhausted before budget; partial corpus is not launchable')
            reason = web_filter(doc)
            if reason:
                counters[reason] += 1
                continue
            text = doc['text']
            if index.reject(text):
                counters['overlap_or_duplicate'] += 1
                continue
            n = count(text)
            host = (urlsplit(doc.get('url', '')).hostname or '').lower().removeprefix('www.')
            if host_tokens[host] + n > budget * cfg['data']['max_host_fraction']:
                counters['host_cap'] += 1
                continue
            if total + n > budget:
                counters['budget_tail_skip'] += 1
                if budget - total <= tolerance:
                    break
                continue
            row = dict(doc, id='fineweb-train-' + str(doc['id']), source='HuggingFaceFW/fineweb-2',
                source_revision=WEB_REV, source_split='train', raw_tokens=n, host=host,
                normalized_text_sha256=sha(norm(text).encode()))
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
            total += n
            web_tokens += n
            host_tokens[host] += n
            counters['web_selected'] += 1
            index.add_train(text)
            if counters['web_selected'] % 1000 == 0:
                print(json.dumps(dict(raw_tokens=total, counters=counters)), flush=True)
            if budget - total <= tolerance:
                break
    if not 0 <= budget - total <= tolerance:
        raise ValueError('Source exhausted before target; no completion manifest written')
    for name, split in [('dev', 'wiki_dev'), ('wiki_eval', 'wiki_eval'), ('web_eval', 'web_eval')]:
        with (output / f'{name}.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
            for row in groups[split]:
                stream.write(json.dumps(dict(row, raw_tokens=count(row['text'])), ensure_ascii=False) + '\n')
    from random import Random
    sample = []
    rng = Random(3407)
    for i, line in enumerate((output / 'train.jsonl').open(encoding='utf-8')):
        row = json.loads(line)
        if i < 50:
            sample.append(row)
        else:
            j = rng.randrange(i + 1)
            if j < 50:
                sample[j] = row
    (output / 'review-sample.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in sample), encoding='utf-8')
    manifest = dict(status='prepared_requires_sample_review_and_gpu_gates', model=cfg['model'],
        raw_tokens=total, wikipedia_raw_tokens=wiki_tokens, fineweb_raw_tokens=web_tokens,
        source_files=sources, web_revision=WEB_REV, web_files=files, web_split='train',
        original_manifest_sha256=sha((original / 'cpt-data-manifest-v02.json').read_bytes()),
        protected_packets=dict(protected_files), counters=counters, host_tokens=host_tokens,
        files={p.name: sha(p.read_bytes()) for p in output.glob('*.jsonl')},
        limitations=['New FineWeb selection and new tokenizer; not an exact historical corpus replay',
            'Full five-word containment >=0.8 against protected packets and held-outs; short strings and semantic paraphrases may escape',
            'Training near-duplicate candidate search uses 12 bottom hashes, >=2 shared; approximate',
            'Pinned four-shard shuffled convenience sample, not population representative',
            'Inherited Wikipedia selection and held-outs, exact reconstructed split hashes verified'])
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(status=manifest['status'], raw_tokens=total)), flush=True)


if __name__ == '__main__':
    main()
