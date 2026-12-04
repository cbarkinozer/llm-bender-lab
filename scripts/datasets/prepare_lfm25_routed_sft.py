"""Route SFT targets by prompt language: Turkish rows keep the LFM3 exp-021 targets, English rows take the
reviewed LFM2.5 self-distill targets. Same exp-021 prompts; English prompts without an approved self-distill
answer are dropped, Turkish self-distill answers are not used."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_lfm25_moe_sft as lfm3
import prepare_lfm25_selfdistill_sft as selfd
from prepare_lfm25_moe_sft import ROOT, encode, rows, sha, write

EXPECTED = {'tr_lfm3': 823, 'en_selfdistill': 1595, 'en_dropped': 206, 'tr_selfdistill_unused': 236}


def route(lfm3_rows, self_rows):
    """Return [(row, source)] in exp-021 order plus routing counts; fail on any identity drift."""
    by_id = {r['id']: r for r in self_rows}
    if len(by_id) != len(self_rows) or not by_id.keys() <= {r['id'] for r in lfm3_rows}:
        raise ValueError('Self-distill ids must be unique exp-021 ids')
    out, counts = [], Counter()
    for r in lfm3_rows:
        s = by_id.get(r['id'])
        if s is not None and any(s.get(k) != r.get(k) for k in ('prompt', 'tools', 'lang', 'category', 'core_id')):
            raise ValueError('Prompt/metadata differs between packs: ' + r['id'])
        if r['lang'] == 'tr':
            out.append((lfm3.native_row(r), 'lfm3-exp021'))
            counts['tr_lfm3'] += 1
            counts['tr_selfdistill_unused'] += s is not None
        elif r['lang'] == 'en':
            if s is None:
                counts['en_dropped'] += 1
                continue
            out.append((selfd.native_row(s), 'lfm25-selfdistill-merged-v01'))
            counts['en_selfdistill'] += 1
        else:
            raise ValueError('Unexpected language: ' + r['id'])
    return out, dict(counts)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tokenizer', required=True, help='Pinned CPT tokenizer directory or repo')
    p.add_argument('--revision')
    p.add_argument('--exp', required=True, type=Path, help='Experiment directory with config.json; data-local/ is created there')
    a = p.parse_args()
    import transformers
    from transformers import AutoTokenizer
    exp = a.exp.resolve()
    cfg = json.loads((exp / 'config.json').read_text(encoding='utf-8'))
    self_source = selfd.SOURCE_DIR / 'train.jsonl'
    if sha(lfm3.SOURCE) != lfm3.SOURCE_SHA or sha(self_source) != selfd.SOURCE_SHA:
        raise ValueError('Source pack hash mismatch')
    lfm3_rows, self_rows = rows(lfm3.SOURCE), rows(self_source)
    if len(lfm3_rows) != 2624 or len({r['id'] for r in lfm3_rows}) != 2624 or len(self_rows) != selfd.SOURCE_ROWS:
        raise ValueError('Source row identity mismatch')
    routed, counts = route(lfm3_rows, self_rows)
    if counts != EXPECTED:
        raise ValueError('Routing counts changed: ' + json.dumps(counts))
    data = [r for r, _ in routed]
    tok = AutoTokenizer.from_pretrained(a.tokenizer, revision=a.revision)
    encoded, decoded = zip(*(encode(r, tok) for r in data))
    lengths = sorted(len(r['input_ids']) for r in encoded)
    if lengths[-1] > cfg['training']['max_length']:
        raise ValueError('Increase the documented context; never silently truncate: ' + str(lengths[-1]))
    overlaps, packet_hashes = selfd.overlap_hits(data, cfg)
    if overlaps:
        raise ValueError('Potential evaluation overlap needs review: ' + json.dumps(overlaps[:15]))
    out = exp / 'data-local'
    out.mkdir(exist_ok=False)
    routing = [dict(id=r['id'], lang=r['lang'], category=r['category'], target_source=s) for r, s in routed]
    for name, values in [('native-train.jsonl', data), ('tokenized-train.jsonl', encoded), ('routing.jsonl', routing)]:
        (out / name).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in values), encoding='utf-8', newline='\n')
    groups = {(r['category'], r['lang']) for r in data}
    indices = sorted({0, len(data)-1} | {next(i for i, r in enumerate(data) if (r['category'], r['lang']) == g) for g in groups})
    write(out / 'rendered-review.json', [dict(id=data[i]['id'], target_source=routed[i][1], **decoded[i]) for i in indices])
    rel = lambda path: str(Path(path).resolve().relative_to(ROOT)).replace('\\', '/')
    report = dict(status='cpu-audited', rows=len(data), routing=counts,
        sources={'lfm3-exp021': dict(path=rel(lfm3.SOURCE), sha256=lfm3.SOURCE_SHA),
                 'lfm25-selfdistill-merged-v01': dict(path=rel(self_source), sha256=selfd.SOURCE_SHA,
                     provenance_sha256=sha(selfd.SOURCE_DIR / 'train-provenance.jsonl'),
                     manifest_sha256=sha(selfd.SOURCE_DIR / 'manifest.json'))},
        builder_sha256=sha(__file__), helper_builder_sha256={n: sha(Path(__file__).parent / n)
            for n in ['prepare_lfm25_moe_sft.py', 'prepare_lfm25_selfdistill_sft.py']},
        config_sha256=sha(exp / 'config.json'), transformers_version=transformers.__version__,
        files={n: sha(out / n) for n in ['native-train.jsonl', 'tokenized-train.jsonl', 'routing.jsonl', 'rendered-review.json']},
        tokenizer_files={f.name: sha(f) for f in Path(a.tokenizer).glob('*') if f.is_file()} if Path(a.tokenizer).is_dir() else {},
        template_sha256=hashlib.sha256(tok.chat_template.encode()).hexdigest(), eos_id=tok.eos_token_id, pad_id=tok.pad_token_id,
        categories=dict(Counter(f"{r['lang']}/{r['category']}" for r in data)),
        tool_rows=sum(bool(r.get('tools')) for r in data),
        rows_without_thinking=dict(Counter(s for r, s in routed if not r['completion'][0].get('thinking'))),
        lengths={str(q): lengths[min(len(lengths)-1, int((len(lengths)-1)*q/100))] for q in [0, 50, 90, 95, 99, 100]},
        input_tokens=sum(lengths), supervised_tokens=sum(sum(v != -100 for v in r['labels'][1:]) for r in encoded),
        truncation=0, packing=False, protected_packets=packet_hashes, overlap_hits=overlaps,
        limitations='Targets come from two teachers chosen by prompt language: LFM3-1.7B for all Turkish rows, the original '
                    'LFM2.5-8B-A1B (reviewed self-distill) for English rows. 206 English prompts without an approved '
                    'self-distill answer are dropped. 13-word/exact prompt overlap checks miss semantic paraphrases.')
    write(out / 'manifest.json', report)
    write(exp / 'data-audit.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
