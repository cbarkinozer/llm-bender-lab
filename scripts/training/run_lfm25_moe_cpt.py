"""Pinned Unsloth MoE QLoRA CPT with measured gates and no implicit launch."""
import argparse
from collections import Counter
import hashlib
import importlib.metadata as metadata
import json
import math
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SOURCE_FILES = [
    'scripts/training/run_lfm25_moe_cpt.py', 'scripts/evaluation/lfm25_moe_quality.py',
    'scripts/evaluation/score_cetvel_generation.py', 'scripts/evaluation/score_lfm3_writing_probe.py',
    'scripts/evaluation/lfm3_eval_v2_scoring.py',
]
os.environ.setdefault('UNSLOTH_RETURN_LOGITS', '1')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, default=str) + '\n', encoding='utf-8')
    temporary.replace(path)


def pack_documents(rows, tokenizer, length):
    """EOS-delimited wrapped blocks, explicit labels, with padded final tail retained.

    Documents in one block share causal attention/conv state. EOS is a textual
    separator, not an attention or convolution reset. Count shifted loss tokens.
    """
    if length < 3 or tokenizer.eos_token_id is None or tokenizer.pad_token_id is None:
        raise ValueError('Need length >=3 and explicit EOS/pad IDs')
    pending = []
    stats = Counter(documents=0, raw_tokens=0, eos_tokens=0, input_tokens=0, supervised_tokens=0)
    for row in rows:
        ids = tokenizer(row['text'], add_special_tokens=False)['input_ids']
        if not ids:
            raise ValueError('Empty tokenized document')
        if 'raw_tokens' in row and len(ids) != row['raw_tokens']:
            raise ValueError('Tokenizer count differs from frozen corpus')
        stats['documents'] += 1
        stats['raw_tokens'] += len(ids)
        stats['eos_tokens'] += 1
        pending.extend(ids + [tokenizer.eos_token_id])
        # Keep >=2 tail tokens so no row has zero shifted loss targets.
        while len(pending) >= length + 2:
            block, pending = pending[:length], pending[length:]
            stats['input_tokens'] += len(block)
            stats['supervised_tokens'] += len(block) - 1
            yield dict(input_ids=block, attention_mask=[1] * length, labels=block.copy())
    tail_blocks = [pending] if len(pending) <= length else [pending[:length - 1], pending[length - 1:]]
    for block in tail_blocks:
        if not block:
            continue
        n = len(block)
        if n < 2:
            raise ValueError('A packed row would have no shifted loss targets')
        pad = length - n
        stats['input_tokens'] += n
        stats['supervised_tokens'] += max(0, n - 1)
        yield dict(input_ids=block + [tokenizer.pad_token_id] * pad,
                   attention_mask=[1] * n + [0] * pad, labels=block + [-100] * pad)


def load_rows(path):
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            yield json.loads(line)


def audit_quantization(model, expected):
    from bitsandbytes.nn import Params4bit
    experts = []
    for name, p in model.named_parameters():
        if '.experts.' in name and name.endswith(('gate_up_proj', 'down_proj')):
            state = getattr(p, 'quant_state', None)
            experts.append(dict(name=name, quantized=isinstance(p, Params4bit) and state is not None,
                quant_type=getattr(state, 'quant_type', None), shape=getattr(state, 'shape', None),
                device=str(p.device), storage_bytes=p.numel() * p.element_size()))
    valid = len(experts) == expected and all(e['quantized'] and e['quant_type'] == 'nf4'
        and e['device'].startswith('cuda') for e in experts)
    return dict(passed=valid, expected_tensors=expected, expert_tensors=experts,
                footprint_bytes=model.get_memory_footprint())


def audit_adapters(model, expected_expert_wrappers):
    names = [n for n, p in model.named_parameters() if p.requires_grad]
    bad = [n for n in names if 'lora_' not in n]
    expert_wrappers = [n for n, m in model.named_modules()
        if getattr(m, 'parameter_name', None) in ('gate_up_proj', 'down_proj') and hasattr(m, 'lora_A')]
    embeddings_frozen = not any(p.requires_grad for module in
        (model.get_input_embeddings(), model.get_output_embeddings()) for p in module.parameters())
    return dict(passed=bool(names) and not bad and embeddings_frozen and len(expert_wrappers) == expected_expert_wrappers,
        unexpected_trainables=bad, embeddings_frozen=embeddings_frozen,
        trainable_names=names, expert_wrappers=expert_wrappers,
        trainable_parameters=sum(p.numel() for p in model.parameters() if p.requires_grad))


def fingerprint(cfg, corpus, environment):
    return hashlib.sha256(json.dumps(dict(config=cfg, corpus=corpus,
        source_sha256={name: digest(ROOT / name) for name in SOURCE_FILES}, environment=environment), sort_keys=True).encode()).hexdigest()


def git_provenance():
    if (ROOT / '.git').exists():
        status = subprocess.check_output(['git', 'status', '--short'], cwd=ROOT, text=True)
        return dict(git_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            git_status=status, git_dirty=bool(status),
            relevant_git_diff=subprocess.check_output(['git', 'diff', 'HEAD', '--', *SOURCE_FILES], cwd=ROOT, text=True, encoding='utf-8'))
    bundle = ROOT / 'SOURCE-BUNDLE.json'
    if not bundle.exists():
        raise ValueError('Need a Git checkout or verified launch source bundle')
    snapshot = json.loads(bundle.read_text(encoding='utf-8'))
    for name, expected in snapshot['files'].items():
        if digest(ROOT / name) != expected:
            raise ValueError('Launch bundle source modified: ' + name)
    return dict(source_bundle=snapshot, source_bundle_sha256=digest(bundle))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment-dir', type=Path, required=True)
    parser.add_argument('--mode', choices=['check', 'baseline', 'smoke', 'tiny-overfit', 'benchmark', 'train', 'evaluate'], required=True)
    parser.add_argument('--run-id', default='run-01')
    parser.add_argument('--resume-from-checkpoint', type=Path)
    parser.add_argument('--adapter', type=Path, help='Required for post-training evaluation')
    a = parser.parse_args()
    if Path(a.run_id).name != a.run_id or a.run_id in ('.', '..'):
        parser.error('run-id must be one directory name')
    base = a.experiment_dir.resolve()
    cfg = json.loads((base / 'config.yaml').read_text(encoding='utf-8'))
    corpus = base / cfg['data']['corpus']
    problems = []
    if cfg['model']['repo'] != 'LiquidAI/LFM2.5-8B-A1B':
        raise ValueError('This experiment requires the instructed checkpoint')
    if len(cfg['model']['revision']) != 40:
        raise ValueError('Model must be pinned to a commit')
    if not (corpus / 'manifest.json').exists():
        problems.append('Frozen corpus has not been built')
    review_file = base / cfg['data']['sample_review']
    if not review_file.exists():
        problems.append('Corpus sample review pending')
    if a.mode == 'check':
        print(json.dumps(dict(status='prepared_gpu_validation_pending', problems=problems,
            gpu_gates_pending=[name for name in ('baseline', 'smoke', 'tiny-overfit', 'benchmark')
                if not (base / f'results-local/gates/{name}.json').exists()],
            model=cfg['model'], training=cfg['training']), indent=2))
        return
    if not (corpus / 'manifest.json').exists():
        raise ValueError(problems[0])
    manifest = json.loads((corpus / 'manifest.json').read_text(encoding='utf-8'))
    if manifest['model'] != cfg['model']:
        raise ValueError('Corpus uses a different tokenizer/model revision')
    if not 0 <= cfg['data']['target_raw_tokens'] - manifest['raw_tokens'] <= cfg['data']['budget_tolerance_tokens']:
        raise ValueError('Frozen corpus token budget differs from the experiment')
    for name, expected in manifest['files'].items():
        if digest(corpus / name) != expected:
            raise ValueError('Frozen corpus checksum mismatch: ' + name)
    if a.mode == 'train':
        review = json.loads(review_file.read_text(encoding='utf-8'))
        if not review.get('passed') or review.get('manifest_sha256') != digest(corpus / 'manifest.json'):
            raise ValueError('Sample review absent, failed or stale')
        protection = json.loads((base / 'data-local/evaluation-leakage-audit.json').read_text(encoding='utf-8'))
        if not protection.get('passed') or protection['corpus_manifest_sha256'] != digest(corpus / 'manifest.json') or protection['packets'] != cfg['evaluation']['packets']:
            raise ValueError('Evaluation packet leakage audit absent, failed or stale')
    # Eager inference avoids invalid sampling probabilities in the static/compiled path.
    if a.mode in ('baseline', 'evaluate'):
        os.environ['UNSLOTH_DISABLE_STATIC_GENERATION'] = '1'
        os.environ['UNSLOTH_COMPILE_DISABLE'] = '1'
    # Import Unsloth before torch/transformers/PEFT so its load-time patches apply.
    from unsloth import FastLanguageModel
    import torch
    from datasets import Dataset
    from transformers import BitsAndBytesConfig, Trainer, TrainingArguments, TrainerCallback, default_data_collator, set_seed
    if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
        raise ValueError('Expose exactly one CUDA GPU, e.g. CUDA_VISIBLE_DEVICES=0')
    if not torch.cuda.is_bf16_supported():
        raise ValueError('BF16 CUDA support required')
    t = cfg['training']
    set_seed(t['seed'])
    packages = {p: metadata.version(p) for p in ('torch', 'transformers', 'peft', 'trl', 'unsloth', 'unsloth_zoo', 'bitsandbytes', 'datasets', 'accelerate')}
    direct_urls = {}
    for p, commit in cfg['upstream_commits'].items():
        url = json.loads(metadata.distribution(p).read_text('direct_url.json') or '{}')
        if url.get('vcs_info', {}).get('commit_id') != commit:
            raise ValueError('Required upstream source revision missing: ' + p)
        direct_urls[p] = url
    environment = dict(packages=packages, direct_urls=direct_urls, gpu=torch.cuda.get_device_name(0),
        total_vram=torch.cuda.get_device_properties(0).total_memory, cuda=torch.version.cuda)
    identity = fingerprint(cfg, digest(corpus / 'manifest.json'), environment)
    gates = base / 'results-local/gates'
    if a.mode == 'train':
        for name in ('baseline', 'smoke', 'tiny-overfit', 'benchmark'):
            receipt = json.loads((gates / f'{name}.json').read_text(encoding='utf-8'))
            if not receipt.get('passed') or receipt['identity'] != identity:
                raise ValueError('Missing, failed, or stale GPU gate: ' + name)
    if a.resume_from_checkpoint and a.mode != 'train':
        parser.error('Resume is only supported in train mode')
    if a.mode == 'evaluate' and not a.adapter:
        parser.error('evaluate requires --adapter')
    out = base / 'results-local' / a.mode / a.run_id
    if a.resume_from_checkpoint:
        checkpoint = a.resume_from_checkpoint.resolve()
        if checkpoint.parent != out.resolve() or not (checkpoint / 'trainer_state.json').exists():
            raise ValueError('Resume checkpoint must belong to this run')
        previous = json.loads((out / 'run-manifest.json').read_text(encoding='utf-8'))
        if previous['identity'] != identity:
            raise ValueError('Resume config, data, code or environment differs')
    else:
        out.mkdir(parents=True, exist_ok=False)
    for name in SOURCE_FILES:
        destination = out / 'source-snapshot' / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, destination)
    write(out / 'run-manifest.json', dict(identity=identity, mode=a.mode, argv=sys.argv, config=cfg,
        environment=environment, source=git_provenance(),
        adapter_files={p.name: digest(p) for p in a.adapter.iterdir() if p.is_file()}
            if a.mode == 'evaluate' else None,
        started_unix=time.time(), corpus_manifest_sha256=digest(corpus / 'manifest.json')))
    (out / 'requirements-freeze.txt').write_text(subprocess.check_output([sys.executable, '-m', 'pip', 'freeze'], text=True), encoding='utf-8')
    torch.cuda.reset_peak_memory_stats()
    model, tok = FastLanguageModel.from_pretrained(model_name=cfg['model']['repo'],
        revision=cfg['model']['revision'], use_exact_model_name=True,
        max_seq_length=cfg['evaluation']['context_length'] if a.mode in ('baseline', 'evaluate') else t['max_length'],
        dtype=torch.bfloat16, load_in_4bit=True,
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
            bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16),
        device_map={'': 0}, trust_remote_code=False, use_gradient_checkpointing='unsloth',
        attn_implementation=t['attention'])
    if model.config.model_type != 'lfm2_moe':
        raise ValueError('Unexpected model architecture')
    quant = audit_quantization(model, cfg['model']['expected_expert_tensors'])
    write(out / 'quantization-audit.json', quant)
    if not quant['passed']:
        raise ValueError('Experts are not all NF4 on CUDA; refusing partial QLoRA')
    if tok.pad_token_id is None or tok.eos_token_id is None:
        raise ValueError('Checkpoint must define pad and EOS tokens')
    template = tok.chat_template
    write(out / 'tokenizer-audit.json', dict(eos_id=tok.eos_token_id, pad_id=tok.pad_token_id,
        chat_template_sha256=hashlib.sha256((template or '').encode()).hexdigest()))
    length = t['max_length']
    # Materialize fixed blocks once: no trainer-dependent text formatting or masking.
    def dataset(split):
        return Dataset.from_generator(lambda: pack_documents(load_rows(corpus / f'{split}.jsonl'), tok, length),
            cache_dir=str(base / 'data-local/packed-cache'))
    dev = dataset('dev')
    train = dataset('train') if a.mode not in ('baseline', 'evaluate') else dev
    total_steps = math.ceil(len(train) / (t['micro_batch_size'] * t['gradient_accumulation_steps'])) * t['epochs']
    packed_supervised = sum(sum(v != -100 for v in labels[1:]) for labels in train['labels'])
    write(out / 'exposure-plan.json', dict(packed_rows=len(train), max_length=length,
        supervised_shifted_tokens=packed_supervised, optimizer_steps=total_steps,
        raw_tokens=manifest['raw_tokens'], separator='one EOS per document',
        packing='wrapped; causal and conv state shared across EOS; final padding masked'))
    if a.mode not in ('baseline', 'evaluate'):
        model = FastLanguageModel.get_peft_model(model, r=t['lora_rank'], lora_alpha=t['lora_alpha'],
            target_modules=t['target_modules'], target_parameters=t['target_parameters'],
            lora_dropout=t['lora_dropout'], bias='none', use_rslora=t['use_rslora'], random_state=t['seed'],
            use_gradient_checkpointing='unsloth')
        adapter_audit = audit_adapters(model, cfg['model']['expected_expert_tensors'])
        write(out / 'adapter-audit.json', adapter_audit)
        if not adapter_audit['passed']:
            raise ValueError('Missing expert adapters or unintended trainable base/router/embedding weights')
    elif a.mode == 'evaluate':
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, str(a.adapter), is_trainable=False)
    model.config.use_cache = False
    model.config.output_router_logits = False
    stop = [False]
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.__setitem__(0, True))
    grad_seen = dict(all_finite=True, expert_nonzero=False, other_nonzero=False, audits=0)
    throughput = dict(tokens=0, started=None, start_step=0)
    class AuditCallback(TrainerCallback):
        def on_pre_optimizer_step(self, args, state, control, model=None, **kwargs):
            # Diagnostics audit every update; long runs audit the first few updates.
            if a.mode in ('train', 'benchmark') and grad_seen['audits'] >= 3:
                return
            grad_seen['audits'] += 1
            for name, param in model.named_parameters():
                if param.requires_grad and param.grad is not None:
                    if not torch.isfinite(param.grad).all().item():
                        grad_seen['all_finite'] = False
                        raise ValueError('Nonfinite gradient: ' + name)
                    if torch.count_nonzero(param.grad).item():
                        grad_seen['expert_nonzero' if '.experts.' in name else 'other_nonzero'] = True
        def on_step_end(self, args, state, control, **kwargs):
            if state.global_step == cfg['diagnostics']['benchmark_discard_steps']:
                torch.cuda.synchronize()
                throughput.update(tokens=0, started=time.perf_counter(), start_step=state.global_step)
            if stop[0]:
                control.should_save = True
                control.should_training_stop = True
    class ExposureTrainer(Trainer):
        def training_step(self, model, inputs, *args, **kwargs):
            n = int((inputs['labels'][:, 1:] != -100).sum())
            if throughput['started'] is not None:
                throughput['tokens'] += n
            with (out / 'token-exposure.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(dict(step=self.state.global_step, supervised_shifted_tokens=n)) + '\n')
            return super().training_step(model, inputs, *args, **kwargs)
    max_steps = {'smoke': 3, 'tiny-overfit': 30, 'benchmark': cfg['diagnostics']['benchmark_steps']}.get(a.mode, -1)
    if a.mode == 'tiny-overfit':
        train = train.select(range(min(2, len(train))))
        dev = train
    elif a.mode == 'smoke':
        train = train.select(range(min(8, len(train))))
    args = TrainingArguments(output_dir=str(out), num_train_epochs=t['epochs'], max_steps=max_steps,
        per_device_train_batch_size=t['micro_batch_size'], per_device_eval_batch_size=1,
        gradient_accumulation_steps=t['gradient_accumulation_steps'] if a.mode in ('train', 'benchmark') else 1,
        learning_rate=t['learning_rate'], warmup_steps=math.ceil((max_steps if max_steps > 0 else total_steps) * t['warmup_ratio']), lr_scheduler_type=t['scheduler'],
        bf16=True, fp16=False, gradient_checkpointing=True, optim=t['optimizer'],
        weight_decay=t['weight_decay'], max_grad_norm=t['max_grad_norm'], seed=t['seed'], data_seed=t['seed'],
        dataloader_num_workers=0, logging_steps=1 if a.mode != 'train' else 10,
        save_strategy='steps' if a.mode == 'train' else 'no', save_steps=t['save_steps'], save_total_limit=t['save_total_limit'],
        eval_strategy='no', prediction_loss_only=True, report_to='wandb' if a.mode == 'train' else 'none',
        run_name=cfg['tracking']['run_name'], remove_unused_columns=False)
    write(out / 'effective-training-args.json', args.to_dict())
    if a.mode == 'train':
        os.environ['WANDB_PROJECT'] = cfg['tracking']['project']
        os.environ['WANDB_RUN_GROUP'] = cfg['tracking']['group']
    evaluation_only = a.mode in ('baseline', 'evaluate')
    trainer = None
    if not evaluation_only:
        trainer = ExposureTrainer(model=model, processing_class=tok, args=args, train_dataset=train,
            eval_dataset=dev, data_collator=default_data_collator, callbacks=[AuditCallback()])
    batch = default_data_collator([train[0]]) if evaluation_only else next(iter(trainer.get_train_dataloader()))
    mask = batch['attention_mask'].bool()
    if not torch.equal(batch['labels'][mask], batch['input_ids'][mask]) or not torch.all(batch['labels'][~mask] == -100):
        raise ValueError('Actual CPT batch labels incorrect')
    write(out / 'label-audit.json', dict(passed=True, input_ids=batch['input_ids'][0].tolist(),
        labels=batch['labels'][0].tolist(), decoded=tok.decode(batch['input_ids'][0][mask[0]])))
    initial = None
    if evaluation_only:
        model.eval()
        loss_sum, target_count = 0., 0
        for row in dev:
            inputs = {k: torch.tensor([v], device='cuda') for k,v in row.items()}
            count = int((inputs['labels'][:, 1:] != -100).sum())
            with torch.inference_mode():
                loss_sum += model(**inputs, use_cache=False).loss.item() * count
            target_count += count
        initial = dict(eval_loss=loss_sum / target_count, scored_tokens=target_count)
    elif a.mode == 'tiny-overfit':
        initial = trainer.evaluate()
    result = None
    if a.mode not in ('baseline', 'evaluate'):
        result = trainer.train(resume_from_checkpoint=str(a.resume_from_checkpoint) if a.resume_from_checkpoint else None)
        trainer.save_model(str(out / 'adapter'))
        tok.save_pretrained(out / 'adapter')
        trainer.save_state()
        if a.mode == 'train':
            # Preserve final optimizer/scheduler/RNG as well as the adapter.
            trainer._save_checkpoint(model, trial=None)
    final = trainer.evaluate() if a.mode in ('tiny-overfit', 'train') else initial
    torch.cuda.synchronize()
    elapsed = time.perf_counter() - throughput['started'] if throughput['started'] else None
    rate = throughput['tokens'] / elapsed if elapsed and elapsed > 0 else None
    metrics = dict(initial=initial, final=final, train=result.metrics if result else None)
    if a.mode in ('baseline', 'evaluate'):
        sys.path.insert(0, str(ROOT / 'scripts/evaluation'))
        from lfm25_moe_quality import raw_text_scores, run_quality_suite
        heldout = raw_text_scores(model, tok, corpus, context=t['max_length'])
        metrics['heldout'] = heldout
        # Identical small chat probes before/after; qualitative regression checks only.
        FastLanguageModel.for_inference(model)
        model.eval()
        decoding = cfg['evaluation']['generation']
        samples = []
        for i, prompt in enumerate(cfg['evaluation']['chat_probes']):
            set_seed(decoding['seed'] + i)
            rendered = tok.apply_chat_template([{'role': 'user', 'content': prompt}], tokenize=False, add_generation_prompt=True)
            inputs = tok(rendered, add_special_tokens=False, return_tensors='pt').to('cuda')
            with torch.inference_mode():
                output = model.generate(**inputs, max_new_tokens=decoding['max_new_tokens'], do_sample=True,
                    temperature=decoding['temperature'], top_k=decoding['top_k'], top_p=decoding['top_p'],
                    repetition_penalty=decoding['repetition_penalty'],
                    use_cache=True, pad_token_id=tok.pad_token_id)
            samples.append(dict(prompt=prompt, output=tok.decode(output[0][inputs['input_ids'].shape[1]:], skip_special_tokens=False)))
        write(out / 'chat-probes.json', samples)
        try:
            metrics['quality_suite'] = run_quality_suite(model, tok, cfg, out / 'quality')
        except BaseException as exc:
            path = out / 'quality/manifest.json'
            if path.exists():
                failed = json.loads(path.read_text(encoding='utf-8'))
                failed.update(status='failed', exception_type=type(exc).__name__)
                write(path, failed)
            raise
    passed = not stop[0]
    if a.mode in ('smoke', 'tiny-overfit', 'benchmark', 'train'):
        passed = passed and grad_seen['all_finite'] and grad_seen['expert_nonzero'] and grad_seen['other_nonzero']
        passed = passed and math.isfinite(result.metrics['train_loss'])
    if a.mode == 'tiny-overfit':
        passed = passed and final['eval_loss'] < initial['eval_loss']
    if a.mode in ('baseline', 'evaluate'):
        passed = passed and math.isfinite(initial['eval_loss']) and all(math.isfinite(v['nll']) for v in metrics['heldout'].values())
    if a.mode == 'benchmark':
        passed = passed and bool(rate and rate > 0)
    report = dict(passed=passed, identity=identity, mode=a.mode, metrics=metrics, gradients=grad_seen,
        interrupted=stop[0], peak_allocated_bytes=torch.cuda.max_memory_allocated(),
        peak_reserved_bytes=torch.cuda.max_memory_reserved(), measured_supervised_tokens_per_second=rate,
        eta_training_hours=packed_supervised * t['epochs'] / rate / 3600 if rate else None,
        eta_caveat=f"Excludes setup, baseline, evaluation and periodic checkpoint overhead; benchmark discards first {cfg['diagnostics']['benchmark_discard_steps']} updates",
        output=str(out))
    write(out / 'completion.json', report)
    if a.mode in ('baseline', 'smoke', 'tiny-overfit', 'benchmark'):
        write(gates / f'{a.mode}.json', report)
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit('Run did not pass its completion checks')


if __name__ == '__main__':
    main()
