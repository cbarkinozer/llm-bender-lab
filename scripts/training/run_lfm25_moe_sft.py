"""CPT adapter -> SFT, with separate precision probes and fingerprinted gates."""
import argparse
import gc
import hashlib
import importlib.metadata as metadata
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / 'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'
sys.path.insert(0, str(ROOT/'scripts/evaluation'))
from run_lfm25_moe_cpt import digest, write, audit_quantization, audit_adapters


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def load_rows(path):
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').split('\n') if s.strip()]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', required=True, choices=['smoke','tiny-overfit','benchmark','baseline','train','evaluate','lfm3'])
    p.add_argument('--precision', choices=['bf16','nf4'], default='bf16')
    p.add_argument('--run-id', default='run-01')
    p.add_argument('--adapter', type=Path)
    p.add_argument('--resume-from-checkpoint', type=Path)
    p.add_argument('--protocol', choices=['legacy','paired-card-v01'], default='legacy')
    p.add_argument('--arm', choices=['base','cpt'], default='cpt')
    p.add_argument('--exp', type=Path, default=EXP, help='Experiment directory (config, data-local, results-local)')
    a = p.parse_args()
    if Path(a.run_id).name != a.run_id or a.run_id in ('.','..'):
        p.error('run-id must be a directory name')
    if a.mode == 'evaluate' and not a.adapter:
        p.error('evaluate requires --adapter')
    if a.resume_from_checkpoint and a.mode != 'train':
        p.error('Only train can resume')
    exp = (a.exp if a.exp.is_absolute() else ROOT/a.exp).resolve()
    cfg = read(exp/'config.json')
    if not (ROOT/'.git').exists():
        for name, expected in read(ROOT/'SOURCE-BUNDLE.json')['files'].items():
            if digest(ROOT/name) != expected:
                raise ValueError('Launch bundle modified: '+name)
    t = cfg['training']
    data = exp/'data-local'
    manifest = read(data/'manifest.json')
    review = read(exp/'sample-review.json')
    if review['status'] != 'inspected' or review['rendered_review_sha256'] != manifest['files']['rendered-review.json']:
        raise ValueError('Need the matching rendered sample review')
    if manifest['config_sha256'] != digest(exp/'config.json'):
        raise ValueError('Rebuild data audit after config changes')
    for name, expected in manifest['files'].items():
        if digest(data/name) != expected:
            raise ValueError('Data modified: ' + name)
    if a.protocol == 'legacy' and a.arm != 'cpt':
        p.error('The base arm requires paired-card-v01')
    if a.protocol == 'paired-card-v01':
        cfg['paired_protocol'] = read(exp/'paired-card-v01.json')
        cfg['initialization_arm'] = a.arm
        cfg['tracking'] = dict(cfg['tracking'],run_name=cfg['tracking']['run_name']+'-'+a.arm)
    environment = {n:metadata.version(n) for n in ['torch','transformers','peft','trl','unsloth','unsloth_zoo','bitsandbytes','datasets']}
    environment['gpu_driver'] = subprocess.check_output(['nvidia-smi','--query-gpu=name,driver_version,memory.total',
        '--format=csv,noheader'],text=True).strip()
    sources = {str(f.relative_to(ROOT)):digest(f) for f in [Path(__file__), ROOT/'scripts/training/run_lfm25_moe_cpt.py',
        ROOT/'scripts/datasets/prepare_lfm25_moe_sft.py', ROOT/'scripts/datasets/prepare_lfm25_selfdistill_sft.py',
        ROOT/'scripts/evaluation/lfm25_moe_quality.py',
        ROOT/'scripts/evaluation/score_cetvel_generation.py', ROOT/'scripts/evaluation/score_lfm3_writing_probe.py']}
    if a.protocol != 'legacy':
        for name in ['lfm25_card_suite.py','lfm3_belebele_eval.py','lfm3_guard_eval.py','lfm3_eval_v2_scoring.py']:
            f = ROOT/'scripts/evaluation'/name
            sources[str(f.relative_to(ROOT))] = digest(f)
    identity = hashlib.sha256(json.dumps(dict(config=cfg, data=manifest, review=review, environment=environment, sources=sources,
        precision=a.precision),sort_keys=True).encode()).hexdigest()
    runs = exp/'results-local'/a.precision if a.protocol == 'legacy' else exp/'results-local'/a.protocol/a.arm/a.precision
    if a.mode == 'train':
        for mode in ['smoke','tiny-overfit','benchmark','baseline']:
            receipts = [read(f) for f in (runs/mode).glob('*/receipt.json')]
            if not any(r.get('passed') and r.get('identity') == identity for r in receipts):
                raise ValueError('Missing matching gate: ' + mode)
    out = runs/a.mode/a.run_id
    if a.resume_from_checkpoint:
        previous = read(out/'run-manifest.json')
        if previous['identity'] != identity or a.resume_from_checkpoint.resolve().parent != out.resolve():
            raise ValueError('Resume must belong to the same run and fingerprint')
    else:
        out.mkdir(parents=True, exist_ok=False)
    write(out/'run-manifest.json',dict(identity=identity,config=cfg,environment=environment,sources=sources,
        argv=sys.argv,started_unix=time.time(),git_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
        if (ROOT/'.git').exists() else read(ROOT/'SOURCE-BUNDLE.json'),precision=a.precision))
    if a.mode in ('baseline','evaluate','lfm3'):
        os.environ['UNSLOTH_DISABLE_STATIC_GENERATION'] = '1'
        os.environ['UNSLOTH_COMPILE_DISABLE'] = '1'
    else:
        # CPT's likelihood helper requests full logits on import. Training uses
        # Unsloth's fused CE; returning 8K x vocab logits wastes several GiB.
        os.environ['UNSLOTH_RETURN_LOGITS'] = '0'
    # Import Unsloth first, including its fused-expert load and backward patches.
    from unsloth import FastLanguageModel
    import torch
    from datasets import Dataset
    from huggingface_hub import snapshot_download
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, TrainerCallback, DataCollatorForSeq2Seq, set_seed
    from trl import SFTConfig, SFTTrainer
    if not torch.cuda.is_available():
        raise ValueError('CUDA is required')
    torch.cuda.reset_peak_memory_stats()
    write(out/'hardware.json',dict(gpu=torch.cuda.get_device_name(),cuda=torch.version.cuda,
        total_memory=torch.cuda.get_device_properties(0).total_memory))
    set_seed(t['seed'])
    context = cfg['evaluation']['context_length'] if a.mode in ('baseline','evaluate','lfm3') else t['max_length']
    if a.mode == 'lfm3':
        c = cfg['comparator']
        model = AutoModelForCausalLM.from_pretrained(c['repo'],revision=c['revision'],dtype=torch.bfloat16,
            device_map={'':0},trust_remote_code=True,code_revision=c['revision'])
        tok = AutoTokenizer.from_pretrained(c['repo'],revision=c['revision'],trust_remote_code=True)
        cfg['model'] = c
    else:
        parent = Path(snapshot_download(cfg['parent']['repo'],revision=cfg['parent']['revision'],
            allow_patterns=['adapter_config.json','adapter_model.safetensors','tokenizer*','chat_template.jinja','special_tokens_map.json']))
        if digest(parent/'adapter_model.safetensors') != cfg['parent']['adapter_sha256']:
            raise ValueError('Wrong CPT adapter weights')
        def load_model(adapter, trainable=False):
            kw = dict(model_name=cfg['model']['repo'],revision=cfg['model']['revision'],use_exact_model_name=True,
                max_seq_length=context,dtype=torch.bfloat16,load_in_4bit=a.precision=='nf4',
                device_map={'':0},trust_remote_code=False,use_gradient_checkpointing='unsloth',attn_implementation='sdpa')
            if a.precision == 'nf4':
                kw['quantization_config'] = BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',
                    bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.bfloat16)
            base, tok = FastLanguageModel.from_pretrained(**kw)
            if any(p.device.type != 'cuda' for p in base.parameters()):
                raise ValueError('CPU/disk offload is not an accepted 4090 fit')
            if a.precision == 'nf4':
                audit = audit_quantization(base,44)
                write(out/'quantization-audit.json',audit)
                if not audit['passed']:
                    raise ValueError('Not all 44 expert tensors are NF4 on CUDA')
            if adapter is not None:
                model = PeftModel.from_pretrained(base,str(adapter),is_trainable=trainable)
            elif trainable:
                recipe = cfg['paired_protocol']['fresh_adapter']
                model = FastLanguageModel.get_peft_model(base,r=32,lora_alpha=16,use_rslora=True,
                    target_modules=recipe['target_modules'],target_parameters=recipe['target_parameters'],
                    lora_dropout=0,bias='none',random_state=t['seed'],use_gradient_checkpointing='unsloth')
            else:
                model = base
            return model, tok
        trainable = a.mode in ('smoke','tiny-overfit','benchmark','train')
        model, tok = load_model(a.adapter if a.mode == 'evaluate' else (parent if a.arm == 'cpt' else None), trainable)
        if model.config.model_type != 'lfm2_moe':
            raise ValueError('Wrong architecture')
        if hashlib.sha256(tok.chat_template.encode()).hexdigest() != manifest['template_sha256']:
            raise ValueError('Training/inference template changed')
        if trainable:
            audit = audit_adapters(model,44)
            write(out/'adapter-audit.json',audit)
            if not audit['passed']:
                raise ValueError('Adapter coverage/freeze checks failed')
            if a.protocol != 'legacy' and sum(p.numel() for p in model.parameters() if p.requires_grad) != 217710592:
                raise ValueError('Paired arms must have exactly the same 217710592 trainable parameters')
            pc = model.peft_config['default']
            if (pc.r,pc.lora_alpha,pc.use_rslora) != (32,16,True):
                raise ValueError('CPT adapter recipe changed')
            model.enable_input_require_grads()
            FastLanguageModel.for_training(model,use_gradient_checkpointing='unsloth')
    model.config.use_cache = False
    model.config.output_router_logits = False
    if a.mode in ('baseline','evaluate','lfm3'):
        # Use the proven eager generation path; no Unsloth static-cache wrapper.
        import types
        from transformers.generation import GenerationMixin
        generation_model = model.get_base_model() if isinstance(model,PeftModel) else model
        generation_model.generate = types.MethodType(GenerationMixin.generate,generation_model)
        model.eval()
        model.generation_config.cache_implementation = 'dynamic'
        started = time.monotonic()
        if a.protocol == 'legacy':
            from lfm25_moe_quality import run_quality_suite
            result = run_quality_suite(model,tok,cfg,out/'quality')
        else:
            from lfm25_card_suite import run_card_suite
            result = run_card_suite(model,tok,cfg,out/'quality',baseline=a.mode=='baseline',lfm3=a.mode=='lfm3')
        write(out/'receipt.json',dict(identity=identity,passed=result['completed'],seconds=time.monotonic()-started,
            result=result,adapter_files={f.name:digest(f) for f in a.adapter.glob('*') if f.is_file()} if a.adapter else None))
        return
    all_rows = load_rows(data/'tokenized-train.jsonl')
    for row in all_rows:
        ids, labels = row['input_ids'],row['labels']
        start = next(i for i,v in enumerate(labels) if v!=-100)
        if not 0 < start < len(ids) <= t['max_length'] or labels[start:] != ids[start:] or tok.eos_token_id not in labels[start:]:
            raise ValueError('Invalid completion mask/length/EOS')
    selected = all_rows
    if a.mode == 'smoke':
        # Include longest activation footprint and tools/reasoning examples.
        selected = sorted(all_rows,key=lambda x:len(x['input_ids']),reverse=True)[:8]
    elif a.mode == 'tiny-overfit':
        selected = all_rows[:20]
    steps = {'smoke':2,'tiny-overfit':30,'benchmark':20}.get(a.mode,-1)
    seen = dict(expert=False,other=False,steps=0)
    clock = dict(start=None,tokens=0)
    class Checks(TrainerCallback):
        def on_pre_optimizer_step(self,args,state,control,model=None,**kw):
            seen['steps'] += 1
            for name,param in model.named_parameters():
                if not param.requires_grad or param.grad is None:
                    continue
                if not bool(torch.isfinite(param.grad).all()):
                    raise ValueError('Nonfinite gradient: '+name)
                if bool(torch.count_nonzero(param.grad)):
                    seen['expert' if '.experts.' in name else 'other'] = True
        def on_step_end(self,args,state,control,**kw):
            if state.global_step == 5:
                torch.cuda.synchronize()
                clock.update(start=time.monotonic(),tokens=0)
    class ExposureTrainer(SFTTrainer):
        def training_step(self,model,inputs,*args,**kw):
            if clock['start'] is not None:
                clock['tokens'] += int((inputs['labels'][:,1:]!=-100).sum())
            return super().training_step(model,inputs,*args,**kw)
    args = SFTConfig(output_dir=str(out),num_train_epochs=t['epochs'],max_steps=steps,
        per_device_train_batch_size=1,per_device_eval_batch_size=1,gradient_accumulation_steps=8,
        learning_rate=t['learning_rate'],lr_scheduler_type=t['scheduler'],warmup_steps=t['warmup_steps'],
        optim=t['optimizer'],weight_decay=t['weight_decay'],max_grad_norm=t['max_grad_norm'],
        bf16=True,fp16=False,gradient_checkpointing=True,gradient_checkpointing_kwargs={'use_reentrant':False},
        max_length=t['max_length'],packing=False,dataset_kwargs={'skip_prepare_dataset':True},
        remove_unused_columns=False,completion_only_loss=False,seed=t['seed'],data_seed=t['seed'],
        save_strategy='steps' if a.mode=='train' else 'no',save_steps=t['save_steps'],save_total_limit=2,
        logging_steps=1,report_to='wandb' if a.mode=='train' else 'none',
        run_name=cfg['tracking']['run_name']+'-'+a.precision,dataloader_num_workers=0)
    os.environ.setdefault('WANDB_PROJECT',cfg['tracking']['project'])
    trainer = ExposureTrainer(model=model,args=args,train_dataset=Dataset.from_list(selected),processing_class=tok,
        data_collator=DataCollatorForSeq2Seq(tok,padding=True,label_pad_token_id=-100),callbacks=[Checks()])
    initial = None
    if a.mode == 'tiny-overfit':
        initial = trainer.evaluate(eval_dataset=Dataset.from_list(selected))['eval_loss']
    started = time.monotonic()
    result = trainer.train(resume_from_checkpoint=str(a.resume_from_checkpoint) if a.resume_from_checkpoint else None)
    expected_steps = steps if steps > 0 else math.ceil(len(all_rows)/8)
    if trainer.state.global_step != expected_steps:
        raise ValueError('Training ended before the planned update count')
    torch.cuda.synchronize()
    seconds = time.monotonic()-started
    rate = clock['tokens']/(time.monotonic()-clock['start']) if clock['start'] is not None else None
    if not seen['expert'] or not seen['other'] or not math.isfinite(result.training_loss):
        raise ValueError('Missing expert/nonexpert learning signal')
    final = trainer.evaluate(eval_dataset=Dataset.from_list(selected))['eval_loss'] if initial is not None else None
    if initial is not None and not final < initial:
        raise ValueError('Tiny overfit did not reduce loss')
    trainer.save_model(str(out/'adapter'))
    tok.save_pretrained(out/'adapter')
    if a.mode == 'train':
        trainer._save_checkpoint(trainer.model,trial=None)
    model = trainer.accelerator.unwrap_model(model,keep_fp32_wrapper=False).eval()
    probe = tok('Merhaba, kısa bir kontrol.',return_tensors='pt').to('cuda')
    with torch.inference_mode():
        before = model(**probe,use_cache=False).logits[:,-1].float().cpu()
    del trainer,model
    gc.collect()
    torch.cuda.empty_cache()
    model,tok = load_model(out/'adapter')
    model.eval()
    with torch.inference_mode():
        after = model(**probe,use_cache=False).logits[:,-1].float().cpu()
    if not torch.equal(before,after):
        raise ValueError('Reload parity failed; inspect wrappers before relaxing tolerance')
    if a.mode == 'smoke':
        import types
        from transformers.generation import GenerationMixin
        generation_model = model.get_base_model()
        generation_model.generate = types.MethodType(GenerationMixin.generate,generation_model)
        model.generation_config.cache_implementation = 'dynamic'
        generated = model.generate(**probe,max_new_tokens=16,do_sample=False,use_cache=True)
        if generated.shape[1] <= probe['input_ids'].shape[1]:
            raise ValueError('Reloaded generation failed')
        write(out/'reload-generation.json',dict(token_ids=generated[0].tolist()))
    if a.mode == 'smoke' and torch.cuda.max_memory_reserved() > torch.cuda.get_device_properties(0).total_memory-1024**3:
        raise ValueError('Less than 1 GiB memory margin at longest training examples')
    write(out/'receipt.json',dict(identity=identity,passed=True,seconds=seconds,metrics=result.metrics,
        gradients=seen,tiny_initial=initial,tiny_final=final,reload_exact=True,gpu=torch.cuda.get_device_name(),
        peak_reserved_bytes=torch.cuda.max_memory_reserved(),supervised_tokens_per_second=rate,
        projected_training_seconds=manifest['supervised_tokens']/rate if rate else None,
        optimizer_steps=math.ceil(len(all_rows)/8),adapter_files={f.name:digest(f) for f in (out/'adapter').glob('*') if f.is_file()}))


if __name__ == '__main__':
    main()
