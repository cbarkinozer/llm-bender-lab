"""Merge a completed BF16 adapter, validate reload, and preserve merge drift."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import time

ROOT=Path(__file__).resolve().parents[2]
EXP=ROOT/'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(8*1024*1024),b''): h.update(chunk)
    return h.hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--adapter',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    receipt=json.loads((a.adapter.parent/'receipt.json').read_text())
    manifest=json.loads((a.adapter.parent/'run-manifest.json').read_text())
    # Planned one-epoch updates come from the receipt (exp-002: 328), not a fixed constant.
    if (not receipt['passed'] or manifest['precision']!='bf16' or '--mode' not in manifest['argv']
            or manifest['argv'][manifest['argv'].index('--mode')+1]!='train' or receipt['gradients']['steps']!=receipt['optimizer_steps']):
        raise ValueError('Need completed one-epoch BF16 training, not a diagnostic adapter')
    for name,expected in receipt['adapter_files'].items():
        if sha(a.adapter/name)!=expected: raise ValueError('Adapter changed: '+name)
    if a.output.exists(): raise ValueError('Preserve existing export')
    cfg=manifest['config']
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM,AutoTokenizer
    # Validate adapter algebra in FP32 before separately measuring BF16 conversion.
    # BF16 MoE routing is sensitive to rounding; BF16 merge equivalence is not assumed.
    torch.set_num_threads(8)
    tok=AutoTokenizer.from_pretrained(cfg['model']['repo'],revision=cfg['model']['revision'])
    base=AutoModelForCausalLM.from_pretrained(cfg['model']['repo'],revision=cfg['model']['revision'],
        dtype=torch.float32,device_map={'':'cpu'},attn_implementation='eager')
    model=PeftModel.from_pretrained(base,str(a.adapter),is_trainable=False).eval()
    model.config.use_cache=False;model.config.output_router_logits=False
    probes=['Merhaba.','2 + 3 =','The capital of France is']
    inputs=[tok(s,return_tensors='pt') for s in probes]
    def logits(m):
        device=next(m.parameters()).device
        with torch.inference_mode():
            return [m(**{k:v.to(device) for k,v in x.items()},use_cache=False).logits[:,-1].float().cpu() for x in inputs]
    def differences(left,right):
        return [dict(max_abs=(x-y).abs().max().item(),top1_same=bool(x.argmax()==y.argmax()),
                     rms=(x-y).square().mean().sqrt().item()) for x,y in zip(left,right)]
    before=logits(model);started=time.monotonic()
    merged=model.merge_and_unload(safe_merge=True).eval()
    if any('lora_' in n for n,_ in merged.named_parameters()): raise ValueError('Unmerged adapter remains')
    fp32_after=logits(merged)
    drift=differences(before,fp32_after)
    if any(d['rms']>1e-4 or d['max_abs']>1e-3 or not d['top1_same'] for d in drift):
        raise ValueError('FP32 adapter algebra failed: '+str(drift))
    print('FP32 merge algebra passed: '+str(drift),flush=True)
    fp32_buffers={name:buf.clone() for name,buf in merged.named_buffers() if buf.dtype==torch.float32}
    merged=merged.to(dtype=torch.bfloat16,device='cuda')
    # Native loading retains FP32 RoPE frequencies and routing buffers.
    for name,buf in fp32_buffers.items():
        parent,_,leaf=name.rpartition('.')
        setattr(merged.get_submodule(parent),leaf,buf.to('cuda'))
    merged.set_attn_implementation('sdpa')
    after=logits(merged)
    conversion_drift=differences(fp32_after,after)
    merged.config.use_cache=True
    # Serialization can allocate contiguous expert shards; use abundant host RAM.
    merged=merged.to('cpu');gc.collect();torch.cuda.empty_cache()
    merged.save_pretrained(a.output,safe_serialization=True,max_shard_size='4GB');tok.save_pretrained(a.output)
    # Drop every owner of the old weights before reloading the native model.
    del model,base,merged;gc.collect();torch.cuda.empty_cache()
    reloaded=AutoModelForCausalLM.from_pretrained(a.output,dtype=torch.bfloat16,device_map={'':0},attn_implementation='sdpa').eval()
    reload_values=logits(reloaded)
    if not all(torch.equal(x,y) for x,y in zip(after,reload_values)): raise ValueError('Merged reload is not exact: '+str(differences(after,reload_values)))
    report=dict(passed=True,adapter_sha256=sha(a.adapter/'adapter_model.safetensors'),training_identity=receipt['identity'],
        source=cfg['model'],arm=cfg['initialization_arm'],precision='bfloat16',merge_drift=drift,reload_exact=True,
        merge_backend='native HF/PEFT CPU FP32',conversion_drift=conversion_drift,
        equivalence_scope='FP32 adapter algebra only; BF16 deployment separately evaluated',
        seconds=time.monotonic()-started,files={f.name:sha(f) for f in a.output.glob('*') if f.is_file()})
    (a.output/'merge-receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(passed=True,merge_drift=drift,conversion_drift=conversion_drift,reload_exact=True)))

if __name__=='__main__': main()
