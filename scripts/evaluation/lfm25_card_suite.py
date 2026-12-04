"""Matched model-card cohorts on HF BF16; native syntax and explicit mode policy."""
import ast
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time

from lfm25_moe_quality import final_answer, write
from lfm3_eval_v2_scoring import score_math, score_toolcall, _assign
from lfm3_belebele_eval import TEMPLATES, LETTERS

ROOT=Path(__file__).resolve().parents[2]
EXP=ROOT/'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'

def rows(path):
    return [json.loads(s) for s in Path(path).read_text(encoding='utf-8').split('\n') if s.strip()]

def callee_name(func):
    """Plain or dotted tool name (`calc` or `finance.calc`); about 40% of the tool packet uses dotted names."""
    parts=[]
    while isinstance(func,ast.Attribute): parts.append(func.attr);func=func.value
    if not isinstance(func,ast.Name): raise ValueError('Expected a plain or dotted function name')
    return '.'.join([func.id]+parts[::-1])

def native_calls(answer):
    """Parse literal Python-style calls only. Never execute model output."""
    blocks=re.findall(r'<\|tool_call_start\|>(.*?)<\|tool_call_end\|>',answer,re.S)
    if not blocks: return []
    calls=[]
    for block in blocks:
        node=ast.parse(block.strip(),mode='eval').body
        if not isinstance(node,ast.List): raise ValueError('Expected a call list')
        for call in node.elts:
            if not isinstance(call,ast.Call) or call.args:
                raise ValueError('Expected a simple keyword-only function call')
            args={}
            for kw in call.keywords:
                if kw.arg is None or kw.arg in args: raise ValueError('Expanded/duplicate arguments')
                args[kw.arg]=ast.literal_eval(kw.value)
            calls.append((callee_name(call.func),args))
    return calls

def render(tok,messages,tools,mode,lfm3):
    # LFM2.5's native template ignores enable_thinking. Empty-think prefill is
    # an explicit intervention, not mislabeled as a supported native switch.
    native_tools=tools
    if tools and not lfm3:
        native_tools=[dict(type='function',function=t) for t in tools]
    text=tok.apply_chat_template(messages,tools=native_tools,tokenize=False,
        add_generation_prompt=True,**({'enable_thinking':mode=='on'} if lfm3 else {}))
    if not lfm3 and mode=='off': text+='<think></think>'
    return text

def check_packets(protocol):
    for spec in protocol['packets'].values():
        p=ROOT/spec['path']
        if hashlib.sha256(p.read_bytes()).hexdigest()!=spec['sha256'] or len(rows(p))!=spec['rows']:
            raise ValueError('Frozen benchmark changed: '+str(p))
    for name,sha in protocol['vendor_files'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha: raise ValueError('IFEval scorer changed')

def likelihood(model,tok,protocol,out,lfm3):
    import torch
    def forward(ids):
        if not ids or len(ids)>12288: raise ValueError('Likelihood context overflow')
        x=torch.tensor([ids],device='cuda')
        with torch.inference_mode(): return model(input_ids=x,use_cache=False).logits
    def lp(text):
        if tok.bos_token_id is None: raise ValueError('Missing native BOS')
        ids=[tok.bos_token_id]+tok(text,add_special_tokens=False)['input_ids']
        logits=forward(ids)[0,:-1].float()
        value=logits.log_softmax(-1).gather(-1,torch.tensor(ids[1:],device='cuda')[:,None]).sum().item()
        if not math.isfinite(value): raise ValueError('Nonfinite likelihood')
        return value
    groups=defaultdict(list)
    with (out/'turblimp.jsonl').open('w',encoding='utf-8') as stream:
        for i,row in enumerate(rows(ROOT/protocol['packets']['turblimp']['path'])):
            good,bad=lp(row['sentence_good']),lp(row['sentence_bad'])
            item=dict(id=row['id'],phenomenon=row['linguistic_phenomenon'],good=good,bad=bad,win=good>bad,tie=good==bad)
            groups[item['phenomenon']].append(item['win']);stream.write(json.dumps(item)+'\n')
            if (i+1)%200==0: print('TurBLiMP',i+1,flush=True)
    grammar=sum(sum(v)/len(v) for v in groups.values())/len(groups)
    metrics={'turblimp_macro_accuracy':dict(value=grammar,n=sum(map(len,groups.values())))}
    letter_ids=[]
    for letter in LETTERS:
        encoded=tok(letter,add_special_tokens=False)['input_ids']
        if len(encoded)!=1: raise ValueError('Letter is not a single token: '+letter)
        letter_ids.append(encoded[0])
    for lang,source in [('en','eng_Latn'),('tr','tur_Latn')]:
        correct=0
        with (out/f'belebele-{lang}.jsonl').open('w',encoding='utf-8') as stream:
            for i,row in enumerate(rows(ROOT/protocol['packets']['belebele_'+source]['path'])):
                options='\n'.join(f'{LETTERS[j]}. {row[f"mc_answer{j+1}"]}' for j in range(4))
                user=TEMPLATES[lang].format(passage=row['flores_passage'],question=row['question'],options=options)
                prompt=render(tok,[dict(role='user',content=user)],None,'off',lfm3)
                ids=tok(prompt,add_special_tokens=False)['input_ids']
                values=forward(ids)[0,-1,letter_ids].float().cpu().tolist()
                if not all(math.isfinite(v) for v in values): raise ValueError('Nonfinite letter logits')
                prediction=LETTERS[max(range(4),key=lambda j:values[j])]
                win=prediction==LETTERS[int(row['correct_answer_num'])-1];correct+=win
                stream.write(json.dumps(dict(id=f'{row["link"]}#{row["question_number"]}',logits=values,prediction=prediction,correct=win))+'\n')
                if (i+1)%100==0: print('Belebele',lang,i+1,flush=True)
        metrics['belebele_'+lang]=dict(value=correct/(i+1),n=i+1)
    write(out/'likelihood-scores.json',metrics)
    return metrics

def score_record(job,raw,answer,closed,lfm3,ifeval):
    family=job['family']
    if family.startswith('math'):
        # Reasoning is already separated; score only the visible answer.
        return dict(correct=score_math(answer,job['gold'],job['language'],False)['correct_any'])
    if family=='toolcall':
        if lfm3:
            result=score_toolcall(raw,job['gold_calls'],job['tools'],True)
            return dict(correct=result['correct'],detail=result)
        try:
            calls=native_calls(answer)
            ok=len(calls)==len(job['gold_calls']) and _assign(calls,job['gold_calls'],job['tools'])
            return dict(correct=bool(ok),calls=calls)
        except (SyntaxError,ValueError,TypeError): return dict(correct=False,parse_error=True)
    if family=='humaneval':
        from lfm3_guard_eval import run_humaneval
        return dict(correct=bool(answer) and run_humaneval(job,answer))
    if family=='ifeval':
        inp=ifeval.InputExample(key=job['key'],instruction_id_list=job['instruction_id_list'],prompt=job['prompt'],kwargs=job['kwargs'])
        strict=ifeval.test_instruction_following_strict(inp,{job['prompt']:answer})
        loose=ifeval.test_instruction_following_loose(inp,{job['prompt']:answer})
        return dict(correct=strict.follow_all_instructions,loose=loose.follow_all_instructions)
    return dict(needs_blind_rating=True)

def run_card_suite(model,tok,cfg,output,baseline=False,lfm3=False):
    import torch
    from transformers import set_seed
    protocol=cfg['paired_protocol'];check_packets(protocol)
    out=Path(output);out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic()
    manifest=dict(status='running',protocol=protocol,model=cfg['model'],initialization_arm=cfg['initialization_arm'],
                  precision='bfloat16',mode_policy=protocol['mode_policy'],baseline_likelihood_only=baseline,count=0)
    write(out/'manifest.json',manifest)
    metrics=likelihood(model,tok,protocol,out,lfm3)
    if baseline:
        manifest.update(status='completed',seconds=time.monotonic()-start)
        write(out/'manifest.json',manifest)
        return dict(completed=True,baseline_likelihood_only=True,metrics=metrics,seconds=manifest['seconds'])
    sys.path.insert(0,str(EXP/'data-local/card-vendor'))
    from instruction_following_eval import evaluation_lib
    eos=model.generation_config.eos_token_id
    eos=eos if isinstance(eos,list) else [eos]
    if not eos or any(v is None for v in eos): raise ValueError('Missing native EOS')
    scored=defaultdict(list)
    jobs=rows(ROOT/protocol['packets']['generation_jobs']['path'])
    with (out/'answers.jsonl').open('w',encoding='utf-8') as stream:
        for i,job in enumerate(jobs):
            rendered=render(tok,job['messages'],job.get('tools'),job['mode'],lfm3)
            inputs=tok(rendered,add_special_tokens=False,return_tensors='pt').to('cuda')
            size=inputs['input_ids'].shape[1]
            if size+job['max_new_tokens']>12288: raise ValueError('No evaluation truncation allowed')
            settings=protocol['sampling']['math' if job['family'].startswith('math') else 'general']
            set_seed(job['seed']);started=time.monotonic()
            with torch.inference_mode():
                output=model.generate(**inputs,do_sample=True,**settings,max_new_tokens=job['max_new_tokens'],
                    eos_token_id=eos,pad_token_id=tok.pad_token_id,use_cache=True)
            ids=output[0,size:].tolist();raw=tok.decode(ids,skip_special_tokens=False)
            # LFM3 on prefills <think>; MoE emits its own optional think block.
            answer,closed=final_answer(('<think>'+raw) if lfm3 and job['mode']=='on' else raw)
            # Code is executed only on the disposable GPU host. Do not expose
            # authentication environment variables to the child scorer.
            import os
            secret_keys=['HF_TOKEN','HF_API_KEY','WANDB_API_KEY']
            saved={k:os.environ.pop(k) for k in secret_keys if k in os.environ}
            try: score=score_record(job,raw,answer,closed,lfm3,evaluation_lib)
            finally: os.environ.update(saved)
            result=dict(job,raw_output=raw,answer=answer,thinking_closed=closed,rendered_prompt=rendered,
                token_ids=ids,generated_tokens=len(ids),seconds=time.monotonic()-started,
                finish_reason='eos' if ids and ids[-1] in eos else 'length_or_other',score=score)
            stream.write(json.dumps(result,ensure_ascii=False)+'\n');stream.flush()
            key='|'.join([job['family'],job.get('language',''),job['mode']])
            scored[key].append(result)
            manifest['count']=i+1;write(out/'manifest.json',manifest)
            print('card',i+1,'/',len(jobs),key,job['id'],len(ids),round(result['seconds'],1),flush=True)
    for key,values in scored.items():
        accuracy=None if values[0]['family']=='writing' else sum(v['score']['correct'] for v in values)/len(values)
        metrics[key]=dict(value=accuracy,n=len(values),eos_rate=sum(v['finish_reason']=='eos' for v in values)/len(values),
                          unclosed_thinking=sum(v['thinking_closed'] is False for v in values))
    write(out/'scores.json',metrics)
    manifest.update(status='completed',seconds=time.monotonic()-start)
    write(out/'manifest.json',manifest)
    return dict(completed=True,count=len(jobs),metrics=metrics,seconds=manifest['seconds'])
