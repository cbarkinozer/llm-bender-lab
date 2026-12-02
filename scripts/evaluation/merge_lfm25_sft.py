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
    if not receipt['passed'] or manifest['precision']!='bf16' or receipt['gradients']['steps']!=328:
        raise ValueError('Need completed one-epoch BF16 training, not a diagnostic adapter')
    for name,expected in receipt['adapter_files'].items():
        if sha(a.adapter/name)!=expected: raise ValueError('Adapter changed: '+name)
    if a.output.exists(): raise ValueError('Preserve existing export')
    cfg=manifest['config'];os.environ['UNSLOTH_RETURN_LOGITS']='1'
    os.environ['UNSLOTH_DISABLE_STATIC_GENERATION']='1';os.environ['UNSLOTH_COMPILE_DISABLE']='1'
    from unsloth import FastLanguageModel
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM,AutoTokenizer
    base,tok=FastLanguageModel.from_pretrained(model_name=cfg['model']['repo'],revision=cfg['model']['revision'],
        use_exact_model_name=True,dtype=torch.bfloat16,load_in_4bit=False,device_map={'':0},
        max_seq_length=12288,trust_remote_code=False,attn_implementation='sdpa')
    model=PeftModel.from_pretrained(base,str(a.adapter),is_trainable=False).eval()
    model.config.use_cache=False;model.config.output_router_logits=False
    probes=['Merhaba.','2 + 3 =','The capital of France is']
    inputs=[tok(s,return_tensors='pt').to('cuda') for s in probes]
    def logits(m):
        with torch.inference_mode(): return [m(**x,use_cache=False).logits[:,-1].float().cpu() for x in inputs]
    before=logits(model);started=time.monotonic()
    merged=model.merge_and_unload(safe_merge=True).eval()
    if any('lora_' in n for n,_ in merged.named_parameters()): raise ValueError('Unmerged adapter remains')
    after=logits(merged)
    drift=[dict(max_abs=(x-y).abs().max().item(),top1_same=bool(x.argmax()==y.argmax()),
                rms=(x-y).square().mean().sqrt().item()) for x,y in zip(before,after)]
    # BF16 merging changes rounding. This gate catches major layout errors;
    # full benchmark scores belong to the actual merged artifact separately.
    if any(d['rms']>.1 or not d['top1_same'] for d in drift): raise ValueError('Unexpected merge drift: '+str(drift))
    merged.config.use_cache=True
    merged.save_pretrained(a.output,safe_serialization=True,max_shard_size='4GB');tok.save_pretrained(a.output)
    # Drop every owner of the old weights before reloading the native model.
    del model,base,merged;gc.collect();torch.cuda.empty_cache()
    reloaded=AutoModelForCausalLM.from_pretrained(a.output,dtype=torch.bfloat16,device_map={'':0},attn_implementation='sdpa').eval()
    reload_values=logits(reloaded)
    if not all(torch.equal(x,y) for x,y in zip(after,reload_values)): raise ValueError('Merged reload is not exact')
    report=dict(passed=True,adapter_sha256=sha(a.adapter/'adapter_model.safetensors'),training_identity=receipt['identity'],
        source=cfg['model'],arm=cfg['initialization_arm'],precision='bfloat16',merge_drift=drift,reload_exact=True,
        seconds=time.monotonic()-started,files={f.name:sha(f) for f in a.output.glob('*') if f.is_file()})
    (a.output/'merge-receipt.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(passed=True,merge_drift=drift,reload_exact=True)))

if __name__=='__main__': main()
