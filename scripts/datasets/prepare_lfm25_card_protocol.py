"""Freeze the LFM3 model-card cohorts for the paired MoE SFT experiment."""
from pathlib import Path
import hashlib
import json
import sys

ROOT=Path(__file__).resolve().parents[2]
EXP=ROOT/'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'
LFM3=ROOT/'experiments/turkish-capability/lfm3-1.7b'
sys.path.insert(0,str(ROOT/'scripts/evaluation'))
from lfm3_guard_eval import HE_PROMPT

def rows(p): return [json.loads(s) for s in p.read_text(encoding='utf-8').split('\n') if s.strip()]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    target=EXP/'paired-card-v01.json'
    if target.exists(): raise ValueError('Preserve frozen protocol')
    packets={}
    def packet(name,path,count):
        if len(rows(path))!=count: raise ValueError(name+' count differs')
        packets[name]=dict(path=path.relative_to(ROOT).as_posix(),sha256=sha(path),rows=count)
        return rows(path)
    packet('turblimp',LFM3/'exp-000-baseline/data-local/turblimp-1600.jsonl',1600)
    for language in ['eng_Latn','tur_Latn']:
        packet('belebele_'+language,LFM3/f'eval-v2/source-cache/belebele-{language}.jsonl',900)
    jobs=[]
    def job(row,family,mode,budget,seed=3407,sample=0):
        jobs.append(dict(row,family=family,mode=mode,max_new_tokens=budget,seed=seed,sample=sample,
                         evaluation_only=True,training_allowed=False))
    # Exactly the 152-item diagnostic's D cell, four independent seeds.
    math=packet('math152',LFM3/'eval-v2/data-local/math-pairs.jsonl',304)
    for row in math:
        if row['language']=='tr':
            for seed in [3407,3408,3409,3410]: job(row,'math152','on',8192,seed)
    final=packet('math_final',LFM3/'exp-021-sft-core-pack-v2/results-local/x-extras/sft-core/prompts-render-final.jsonl',200)
    for row in final:
        for sample in range(4):
            job(dict(row,language=row['lang'],gold=row['check']['gold']),'math_final','on',8192,3407+sample,sample)
    tools=packet('tools',LFM3/'eval-v2/data-local/toolcall-pairs.jsonl',160)
    for row in tools: job(row,'toolcall','on',8192)
    writing=packet('writing',LFM3/'eval-v2/writing-prompts-tr.jsonl',40)
    for row in writing: job(dict(row,messages=[dict(role='user',content=row['prompt'])]),'writing','off',800)
    guard=EXP/'data-local/card-guard'
    ife=packet('ifeval_subset',guard/'ifeval.jsonl',270)
    rest=packet('ifeval_rest',guard/'ifeval-rest.jsonl',271)
    he=packet('humaneval',guard/'humaneval.jsonl',164)
    for mode,budget in [('on',6144),('off',1536)]:
        for row in ife+(rest if mode=='off' else []):
            job(dict(row,id=f'ifeval-{row["key"]}',messages=[dict(role='user',content=row['prompt'])]),'ifeval',mode,budget)
        for row in he:
            job(dict(row,id=row['task_id'],messages=[dict(role='user',content=HE_PROMPT.format(prompt=row['prompt'].rstrip()))]),'humaneval',mode,budget)
    dest=EXP/'data-local/card-jobs.jsonl'
    dest.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in jobs),encoding='utf-8',newline='\n')
    packets['generation_jobs']=dict(path=dest.relative_to(ROOT).as_posix(),sha256=sha(dest),rows=len(jobs))
    train=rows(EXP/'data-local/native-train.jsonl')
    normalize=lambda s:' '.join(s.casefold().split())
    train_prompts={normalize(' '.join(m['content'] for m in r['prompt'])) for r in train}
    hits=[r['id'] for r in jobs if normalize(' '.join(m['content'] for m in r['messages'])) in train_prompts]
    if hits: raise ValueError('Exact train/eval overlap: '+str(hits))
    vendors={p.relative_to(ROOT).as_posix():sha(p) for p in (EXP/'data-local/card-vendor').rglob('*') if p.is_file()}
    protocol=dict(version='paired-card-v01',source_model_card='cbarkinozer/LFM3-1.7B-Turkish-SFT@97ca99c8215320058bd46d02e0d62f21fd54988f',
        hypothesis='Effect of existing CPT initialization on the same subsequent SFT recipe',packets=packets,vendor_files=vendors,
        vendor_revision='e6890f85757dd84e27ca6df2dd30651dafad28e0',
        fresh_adapter=dict(target_modules=['q_proj','k_proj','v_proj','out_proj','in_proj','w1','w2','w3'],
                           target_parameters=['feed_forward.experts.gate_up_proj','feed_forward.experts.down_proj']),
        baseline='Full TurBLiMP and Belebele likelihood before training; generation suite after training for both final arms and LFM3',
        mode_policy='LFM3 native enable_thinking; MoE on=native prompt, off=explicit empty-think prefill, recorded as a separate intervention, not a native toggle',
        sampling=dict(general=dict(temperature=.1,top_k=50,top_p=1.,repetition_penalty=1.1),
                      math=dict(temperature=1.,top_k=20,top_p=.95,repetition_penalty=1.)),
        limitations=['Freshly sampled HF generations are not numerically identical to historical vLLM generations',
                      'Four final-test samples use four explicit seeds, not historical vLLM n=4 RNG streams',
                      'Belebele uses all A-D first-token logits, instead of historical top-20 token extraction',
                      'Writing needs blinded AI/manual ratings; constraint checks are not naturalness',
                      'No causal model-size/MoE claim; single training seed',
                      'Exact-prompt leakage screen plus inherited source splits; no semantic contamination guarantee'],
        exact_prompt_overlap=hits,generation_count=len(jobs))
    target.write_text(json.dumps(protocol,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print('Frozen',len(jobs),'generations per model; protocol SHA256',sha(target))

if __name__=='__main__': main()
