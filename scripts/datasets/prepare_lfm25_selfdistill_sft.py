"""Tokenize the reviewed LFM2.5 self-distill pack for MoE SFT, keeping native targets."""
import argparse
import ast
from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_lfm25_moe_sft import ROOT, encode, norm, rows, sha, write

# exp-002 stays on its fingerprinted builder; this file only reuses its encode/audit helpers.
SOURCE_DIR = ROOT / 'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft/self-distill-local/original-v01/merged-v01'
SOURCE_SHA = '472595c5692fee49b60abce78173f45327c00fdd353861bd85be1b6cfabcdab5'
SOURCE_ROWS = 1831
TOOL = re.compile(r'<\|tool_call_start\|>(\[.*\])<\|tool_call_end\|>', re.S)
VALID = {'number': lambda v: type(v) in (int, float), 'integer': lambda v: type(v) is int,
         'boolean': lambda v: type(v) is bool, 'array': lambda v: isinstance(v, list),
         'object': lambda v: isinstance(v, dict), 'string': lambda v: isinstance(v, str)}


def check_native_tools(row):
    """Validate LFM2.5 pythonic tool calls against the row's schemas; return the call count."""
    text = row['completion'][0]['content']
    match = TOOL.fullmatch(text)
    if not match:
        raise ValueError('Unsupported tool syntax: ' + row['id'])
    try:
        calls = ast.parse(match.group(1), mode='eval').body
    except SyntaxError:
        raise ValueError('Unparsable tool call: ' + row['id']) from None
    if not isinstance(calls, ast.List) or not calls.elts:
        raise ValueError('Tool calls must be a nonempty list: ' + row['id'])
    for call in calls.elts:
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.args:
            raise ValueError('Tool call must be name(keyword=value, ...): ' + row['id'])
        schemas = [t for t in row['tools'] if t['name'] == call.func.id]
        if len(schemas) != 1:
            raise ValueError('Unknown tool: ' + row['id'])
        props = schemas[0]['parameters']['properties']
        args = {}
        for kw in call.keywords:
            if kw.arg is None or kw.arg in args or kw.arg not in props:
                raise ValueError('Unknown/duplicate argument: ' + row['id'])
            try:
                args[kw.arg] = ast.literal_eval(kw.value)
            except ValueError:
                raise ValueError('Non-literal argument: ' + row['id']) from None
            kind = props[kw.arg].get('type')
            if kind not in VALID or not VALID[kind](args[kw.arg]):
                raise ValueError('Argument type mismatch: ' + row['id'])
        if not set(schemas[0]['parameters'].get('required', [])) <= args.keys():
            raise ValueError('Missing required arguments: ' + row['id'])
    return len(calls.elts)


def native_row(row):
    # Content is rendered verbatim by the LFM2.5 template, so native tool text stays as generated.
    result = copy.deepcopy(row)
    result.pop('chat_template_kwargs', None)  # enable_thinking is an LFM3 switch.
    answer, = result['completion']
    if answer['role'] != 'assistant' or not answer.get('content') or set(answer) - {'role', 'content', 'thinking'}:
        raise ValueError('Expected one nonempty assistant completion: ' + row['id'])
    if any(t in answer['content'] for t in ('<think>', '</think>', '<|im_end|>')):
        raise ValueError('Reasoning/end tag inside content: ' + row['id'])
    if row.get('tools'):
        check_native_tools(row)
    elif '<|tool_call_start|>' in answer['content']:
        raise ValueError('Tool call without tool schemas: ' + row['id'])
    return result


def overlap_hits(data, cfg):
    """Exact normalized prompts and contiguous 13-word fragments against protected eval packets."""
    protected, packet_hashes = [], {}
    for name, packet in cfg['evaluation']['packets'].items():
        path = ROOT / packet['path']
        if sha(path) != packet['sha256']:
            raise ValueError('Protected packet changed: ' + name)
        packet_hashes[name] = sha(path)
        for r in rows(path):
            texts = [m['content'] for m in r.get('messages', [])] or [r.get('prompt', r.get('sentence_good', ''))]
            protected += [(r['id'], norm(t)) for t in texts if t.strip()]
    exact = {t: rid for rid, t in protected}
    index = {}
    for rid, t in protected:
        words = t.split()
        for i in range(len(words) - 12):
            index.setdefault(' '.join(words[i:i+13]), set()).add(rid)
    overlaps = []
    for r in data:
        prompt = norm(' '.join(m['content'] for m in r['prompt']))
        words = norm(prompt + ' ' + r['completion'][0]['content']).split()
        hits = set().union(*(index.get(' '.join(words[i:i+13]), set()) for i in range(len(words) - 12)))
        if prompt in exact or hits:
            overlaps.append(dict(id=r['id'], protected_ids=sorted(hits | ({exact[prompt]} if prompt in exact else set()))))
    return overlaps, packet_hashes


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
    source = SOURCE_DIR / 'train.jsonl'
    if sha(source) != SOURCE_SHA:
        raise ValueError('Self-distill pack hash mismatch')
    merge = json.loads((SOURCE_DIR / 'manifest.json').read_text(encoding='utf-8'))
    src = rows(source)
    if len(src) != SOURCE_ROWS or len({r['id'] for r in src}) != SOURCE_ROWS or merge['rows'] != SOURCE_ROWS:
        raise ValueError('Source row identity mismatch')
    provenance = rows(SOURCE_DIR / 'train-provenance.jsonl')
    if [r['id'] for r in provenance] != [r['id'] for r in src]:
        raise ValueError('Provenance does not match source rows')
    tok = AutoTokenizer.from_pretrained(a.tokenizer, revision=a.revision)
    data = [native_row(r) for r in src]
    encoded, decoded = zip(*(encode(r, tok) for r in data))
    lengths = sorted(len(r['input_ids']) for r in encoded)
    if lengths[-1] > cfg['training']['max_length']:
        raise ValueError('Increase the documented context; never silently truncate: ' + str(lengths[-1]))
    overlaps, packet_hashes = overlap_hits(data, cfg)
    if overlaps:
        raise ValueError('Potential evaluation overlap needs review: ' + json.dumps(overlaps[:15]))
    out = exp / 'data-local'
    out.mkdir(exist_ok=False)
    for name, values in [('native-train.jsonl', data), ('tokenized-train.jsonl', encoded)]:
        (out / name).write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in values), encoding='utf-8', newline='\n')
    groups = {(r['category'], r['lang']) for r in data}
    indices = sorted({0, len(data)-1} | {next(i for i, r in enumerate(data) if (r['category'], r['lang']) == g) for g in groups})
    write(out / 'rendered-review.json', [dict(id=data[i]['id'], **decoded[i]) for i in indices])
    rel = lambda path: str(Path(path).resolve().relative_to(ROOT)).replace('\\', '/')
    report = dict(status='cpu-audited', rows=len(data), source=rel(source), source_sha256=SOURCE_SHA,
        source_provenance_sha256=sha(SOURCE_DIR / 'train-provenance.jsonl'), source_manifest_sha256=sha(SOURCE_DIR / 'manifest.json'),
        source_passes=dict(Counter(r['pass'] for r in provenance)),
        builder_sha256=sha(__file__), helper_builder_sha256=sha(Path(__file__).parent / 'prepare_lfm25_moe_sft.py'),
        config_sha256=sha(exp / 'config.json'), transformers_version=transformers.__version__,
        files={n: sha(out / n) for n in ['native-train.jsonl', 'tokenized-train.jsonl', 'rendered-review.json']},
        tokenizer_files={f.name: sha(f) for f in Path(a.tokenizer).glob('*') if f.is_file()} if Path(a.tokenizer).is_dir() else {},
        template_sha256=hashlib.sha256(tok.chat_template.encode()).hexdigest(), eos_id=tok.eos_token_id, pad_id=tok.pad_token_id,
        categories=dict(Counter(r['category'] for r in data)), languages=dict(Counter(r['lang'] for r in data)),
        tool_rows=sum(bool(r.get('tools')) for r in data), tool_calls=sum(check_native_tools(r) for r in data if r.get('tools')),
        rows_without_thinking=sum('thinking' not in r['completion'][0] for r in data),
        lengths={str(q): lengths[min(len(lengths)-1, int((len(lengths)-1)*q/100))] for q in [0, 50, 90, 95, 99, 100]},
        input_tokens=sum(lengths), supervised_tokens=sum(sum(v != -100 for v in r['labels'][1:]) for r in encoded),
        truncation=0, packing=False, protected_packets=packet_hashes, overlap_hits=overlaps,
        limitations='Targets are the original LFM2.5-8B-A1B instruct answers, minimally edited in an AI-assisted review; '
                    'rows the review could not repair are excluded, so Turkish prose is thin (most Turkish rows are math). '
                    '13-word/exact prompt overlap checks miss semantic paraphrases and short overlaps.')
    write(out / 'manifest.json', report)
    write(exp / 'data-audit.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
