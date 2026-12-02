"""Generate original LFM2.5 answers to frozen TRAIN prompts, never benchmark prompts."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_lfm25_moe_sft import SOURCE, SOURCE_SHA, rows, sha, write

MODEL = 'LiquidAI/LFM2.5-8B-A1B'
REVISION = 'dd83f5cb02aa2938b66bba9a9998d38d0517c1f3'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--limit', type=int)
    a = p.parse_args()
    assert sha(SOURCE) == SOURCE_SHA, 'Frozen training source changed'
    source = rows(SOURCE)
    assert len(source) == 2624 and len({r['id'] for r in source}) == 2624
    if a.limit:
        source = source[:a.limit]
    a.output.mkdir(parents=True, exist_ok=True)
    identity = dict(model=MODEL, revision=REVISION, source_sha256=SOURCE_SHA,
                    script_sha256=sha(Path(__file__)), limit=a.limit, seed=3407,
                    temperature=0.1, top_p=1.0, top_k=50, repetition_penalty=1.1,
                    max_new_tokens=8192, mode='native prompt; no synthetic thinking prefill',
                    purpose='Raw training targets for owner-supervised minimal editing; not training-ready')
    ident = a.output / 'identity.json'
    if ident.exists():
        assert json.loads(ident.read_text()) == identity, 'Changed generation identity'
    else:
        write(ident, identity)
    dest = a.output / 'original-answers.jsonl'
    previous = rows(dest) if dest.exists() else []
    done = {r['id'] for r in previous}
    assert len(done) == len(previous) and done <= {r['id'] for r in source}
    todo = [r for r in source if r['id'] not in done]
    from transformers import AutoTokenizer, GenerationConfig
    from vllm import LLM, SamplingParams
    tok = AutoTokenizer.from_pretrained(MODEL, revision=REVISION)
    eos = GenerationConfig.from_pretrained(MODEL, revision=REVISION).eos_token_id
    eos = eos if isinstance(eos, list) else [eos]
    assert eos and all(v is not None for v in eos)
    engine = LLM(model=MODEL, tokenizer=MODEL, revision=REVISION, tokenizer_revision=REVISION,
                 dtype='bfloat16', max_model_len=12288, max_num_seqs=16,
                 gpu_memory_utilization=.90, enforce_eager=True, seed=3407,
                 generation_config='vllm', enable_prefix_caching=False)
    started = time.monotonic()
    count = len(previous)
    with dest.open('a', encoding='utf-8') as stream:
        for offset in range(0, len(todo), 16):
            batch = todo[offset:offset+16]
            prompts = []
            for r in batch:
                text = tok.apply_chat_template(r['prompt'], tools=r.get('tools'),
                                               tokenize=False, add_generation_prompt=True)
                ids = tok(text, add_special_tokens=False)['input_ids']
                assert len(ids)+8192 <= 12288, 'Context overflow: '+r['id']
                prompts.append(dict(prompt_token_ids=ids))
            params = SamplingParams(max_tokens=8192, temperature=.1, top_p=1., top_k=50,
                                    repetition_penalty=1.1, seed=3407,
                                    stop_token_ids=eos, ignore_eos=True, detokenize=False)
            outputs = engine.generate(prompts, params, use_tqdm=False)
            for row, output in zip(batch, outputs):
                candidate, = output.outputs
                raw = tok.decode(candidate.token_ids, skip_special_tokens=False)
                record = {k: v for k, v in row.items() if k not in ['completion', 'chat_template_kwargs']}
                record.update(original_answer=raw, original_token_ids=list(candidate.token_ids),
                              finish_reason=candidate.finish_reason, stop_reason=candidate.stop_reason,
                              generated_tokens=len(candidate.token_ids),
                              source_thinking_policy=row.get('chat_template_kwargs'),
                              status='unreviewed', teacher_model=MODEL, teacher_revision=REVISION)
                stream.write(json.dumps(record, ensure_ascii=False)+'\n')
            stream.flush()
            count += len(batch)
            manifest = dict(status='completed' if count == len(source) else 'running',
                            count=count, expected_count=len(source), seconds=time.monotonic()-started,
                            identity=identity)
            write(a.output/'manifest.json', manifest)
            print('training targets', count, '/', len(source), 'seconds', round(manifest['seconds']), flush=True)


if __name__ == '__main__':
    main()
