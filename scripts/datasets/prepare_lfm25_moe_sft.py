"""Adapt the frozen exp-021 pack to LFM2.5 native reasoning and tool syntax."""
import argparse
from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / 'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'
SOURCE = ROOT / 'experiments/turkish-capability/lfm3-1.7b/sft-core-v01/pack-local/lfm3-exp021/train.jsonl'
SOURCE_SHA = '30d0c7852025b7a9d610bbfc5265436b9c8a2db3b026b1bd4efa41164ecad9a4'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rows(path):
    # splitlines also splits literal Unicode line separators inside JSON strings.
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').split('\n') if s.strip()]


def write(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def native_row(row):
    result = copy.deepcopy(row)
    result.pop('chat_template_kwargs', None)  # enable_thinking is an LFM3 switch.
    answer, = result['completion']
    if answer['role'] != 'assistant' or not answer.get('content'):
        raise ValueError('Expected one nonempty assistant completion')
    if row.get('tools'):
        # LFM3 XML is not LFM2.5 tool-call syntax. Parse strictly against schemas.
        text = answer['content'].strip()
        outer = re.fullmatch(r'<tool_call>\s*<function=([^>]+)>\s*(.*?)\s*</function>\s*</tool_call>', text, re.S)
        if not outer:
            raise ValueError('Unsupported tool syntax: ' + row['id'])
        name, body = outer.groups()
        schema, = [t for t in row['tools'] if t['name'] == name]
        matches = list(re.finditer(r'<parameter=([^>]+)>\s*(.*?)\s*</parameter>', body, re.S))
        if re.sub(r'<parameter=([^>]+)>\s*(.*?)\s*</parameter>', '', body, flags=re.S).strip():
            raise ValueError('Unparsed tool arguments: ' + row['id'])
        args = {}
        for match in matches:
            key, value = match.groups()
            if key in args or key not in schema['parameters']['properties']:
                raise ValueError('Unknown/duplicate argument: ' + row['id'])
            kind = schema['parameters']['properties'][key].get('type')
            args[key] = value if kind == 'string' else json.loads(value)
            valid = {'number': lambda v: type(v) in (int, float), 'integer': lambda v: type(v) is int,
                     'boolean': lambda v: type(v) is bool, 'array': lambda v: isinstance(v, list),
                     'object': lambda v: isinstance(v, dict), 'string': lambda v: isinstance(v, str)}
            if kind not in valid or not valid[kind](args[key]):
                raise ValueError('Argument type mismatch: ' + row['id'])
        if not set(schema['parameters'].get('required', [])) <= args.keys():
            raise ValueError('Missing required arguments: ' + row['id'])
        answer['content'] = ''
        answer['tool_calls'] = [{'type': 'function', 'function': {'name': name, 'arguments': args}}]
    return result


def encode(row, tok):
    kwargs = dict(tools=row.get('tools'), tokenize=False, preserve_thinking=True)
    prompt = tok.apply_chat_template(row['prompt'], add_generation_prompt=True, **kwargs)
    full = tok.apply_chat_template(row['prompt'] + row['completion'], add_generation_prompt=False, **kwargs)
    if not full.startswith(prompt):
        raise ValueError('Template prefix mismatch: ' + row['id'])
    ids = tok(full, add_special_tokens=False)['input_ids']
    prefix = tok(prompt, add_special_tokens=False)['input_ids']
    # Do not guess a token boundary when BPE merges across the prefix.
    if ids[:len(prefix)] != prefix:
        raise ValueError('Token prefix mismatch: ' + row['id'])
    labels = [-100] * len(prefix) + ids[len(prefix):]
    if tok.eos_token_id not in labels or not any(v != -100 for v in labels[1:]):
        raise ValueError('Missing EOS or empty target: ' + row['id'])
    target = full[len(prompt):]
    reasoning = row['completion'][0].get('thinking')
    if reasoning and '<think>' + reasoning + '</think>' not in target:
        raise ValueError('Reasoning lost: ' + row['id'])
    if row.get('tools') and ('<|tool_call_start|>' not in target or '<function=' in target):
        raise ValueError('Non-native tool format: ' + row['id'])
    return dict(input_ids=ids, attention_mask=[1]*len(ids), labels=labels), dict(prompt=prompt, target=target)


def norm(text):
    return ' '.join(unicodedata.normalize('NFKC', text).casefold().split())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tokenizer', required=True, help='Pinned CPT tokenizer directory or repo')
    p.add_argument('--revision')
    a = p.parse_args()
    from transformers import AutoTokenizer
    cfg = json.loads((EXP / 'config.json').read_text(encoding='utf-8'))
    if sha(SOURCE) != SOURCE_SHA:
        raise ValueError('Frozen source pack hash mismatch')
    tok = AutoTokenizer.from_pretrained(a.tokenizer, revision=a.revision)
    source = rows(SOURCE)
    if len(source) != 2624 or len({r['id'] for r in source}) != 2624:
        raise ValueError('Source row identity mismatch')
    data = [native_row(r) for r in source]
    encoded, decoded = zip(*(encode(r, tok) for r in data))
    lengths = sorted(len(r['input_ids']) for r in encoded)
    if lengths[-1] > cfg['training']['max_length']:
        raise ValueError('Increase the documented context; never silently truncate: ' + str(lengths[-1]))
    # Exact normalized prompts and long contiguous 13-word protected fragments.
    # This is an additional check; inherited source audits remain relevant.
    protected = []
    packet_hashes = {}
    for name, packet in cfg['evaluation']['packets'].items():
        path = ROOT / packet['path']
        if sha(path) != packet['sha256']:
            raise ValueError('Protected packet changed: ' + name)
        packet_hashes[name] = sha(path)
        for r in rows(path):
            texts = [m['content'] for m in r.get('messages', [])] or [r.get('prompt', r.get('sentence_good', ''))]
            for text in texts:
                if text.strip():
                    protected.append((r['id'], norm(text)))
    exact = {t: rid for rid, t in protected}
    index = {}
    for rid, t in protected:
        words = t.split()
        for i in range(len(words)-12):
            index.setdefault(' '.join(words[i:i+13]), set()).add(rid)
    overlaps = []
    for r in data:
        prompt = norm(' '.join(m['content'] for m in r['prompt']))
        words = norm(prompt + ' ' + r['completion'][0]['content']).split()
        hits = set().union(*(index.get(' '.join(words[i:i+13]), set()) for i in range(len(words)-12)))
        if prompt in exact or hits:
            overlaps.append(dict(id=r['id'], protected_ids=sorted(hits | ({exact[prompt]} if prompt in exact else set()))))
    if overlaps:
        raise ValueError('Potential evaluation overlap needs review: ' + json.dumps(overlaps[:15]))
    out = EXP / 'data-local'
    out.mkdir(exist_ok=False)
    for name, values in [('native-train.jsonl', data), ('tokenized-train.jsonl', encoded)]:
        (out / name).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in values), encoding='utf-8', newline='\n')
    indices = sorted({0, len(data)-1} | {next(i for i,r in enumerate(data) if r['category']==c) for c in {r['category'] for r in data}})
    write(out / 'rendered-review.json', [dict(id=data[i]['id'], **decoded[i]) for i in indices])
    report = dict(status='cpu-audited', rows=len(data), source_sha256=SOURCE_SHA,
        builder_sha256=sha(__file__), config_sha256=sha(EXP/'config.json'),
        files={n: sha(out/n) for n in ['native-train.jsonl', 'tokenized-train.jsonl', 'rendered-review.json']},
        tokenizer_files={f.name: sha(f) for f in Path(a.tokenizer).glob('*') if f.is_file()} if Path(a.tokenizer).is_dir() else {},
        template_sha256=hashlib.sha256(tok.chat_template.encode()).hexdigest(), eos_id=tok.eos_token_id, pad_id=tok.pad_token_id,
        categories=dict(Counter(r['category'] for r in data)), tool_rows=sum(bool(r.get('tools')) for r in data),
        lengths={str(q): lengths[min(len(lengths)-1, int((len(lengths)-1)*q/100))] for q in [0,50,90,95,99,100]},
        input_tokens=sum(lengths), supervised_tokens=sum(sum(v!=-100 for v in r['labels'][1:]) for r in encoded),
        truncation=0, packing=False, protected_packets=packet_hashes, overlap_hits=overlaps,
        limitations='13-word/exact prompt overlap checks miss semantic paraphrases and short overlaps. LFM3-generated targets are cross-model distillation, not MoE self-distillation.')
    write(out/'manifest.json', report)
    write(EXP/'data-audit.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
