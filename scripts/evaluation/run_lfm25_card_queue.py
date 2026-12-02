"""Run the frozen four-arm comparison sequentially; keep training adapters intact."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[2]
EXP=ROOT/'experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'

def read(path): return json.loads(path.read_text())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work-dir',type=Path,required=True)
    p.add_argument('--base-export',type=Path,required=True)
    p.add_argument('--base-output',type=Path,required=True)
    p.add_argument('--protocol',type=Path,default=EXP/'paired-card-v01.json')
    p.add_argument('--skip-profile',action='store_true')
    p.add_argument('--log-name',default='four-card-logs')
    a=p.parse_args()
    work=a.work_dir.resolve();exports=(work/'exports').resolve()
    outputs=a.base_output.parent
    cfg=read(EXP/'config.json')
    logs=work/a.log_name;logs.mkdir(exist_ok=True)
    state=logs/'stages.jsonl'
    def run(label,script,*args):
        with state.open('a') as f:
            f.write(json.dumps(dict(stage=label,status='starting',utc=datetime.now(timezone.utc).isoformat(),
                script_sha256=hashlib.sha256((ROOT/script).read_bytes()).hexdigest(),args=list(map(str,args))))+'\n')
        with (logs/(label+'.log')).open('a') as f:
            subprocess.run([sys.executable,str(ROOT/script),*map(str,args)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True)
        with state.open('a') as f:f.write(json.dumps(dict(stage=label,status='passed',utc=datetime.now(timezone.utc).isoformat()))+'\n')
    def evaluate(arm,model,out,revision=None):
        args=['--protocol',str(a.protocol),'--arm',arm,'--model',str(model),'--output',str(out)]
        if revision:args+=['--revision',revision]
        if not a.skip_profile:
            profile=out/'profile/manifest.json'
            if not profile.exists():run(arm+'-profile','scripts/evaluation/run_lfm25_card_vllm.py','--phase','profile',*args)
            m=read(profile)
            if m['status']!='generated' or m['count']!=m['expected_count']:raise ValueError('Incomplete profile: '+arm)
        likelihood=out/'likelihood/receipt.json'
        if not likelihood.exists():run(arm+'-likelihood','scripts/evaluation/run_lfm25_card_vllm.py','--phase','likelihood',*args)
        if not read(likelihood)['passed']:raise ValueError('Failed likelihood: '+arm)
        manifest=out/'manifest.json'
        if not manifest.exists() or read(manifest)['status'] not in ['generated','completed']:
            run(arm+'-generate','scripts/evaluation/run_lfm25_card_vllm.py','--phase','generate',*args)
        if read(manifest)['status']!='completed':run(arm+'-score','scripts/evaluation/run_lfm25_card_vllm.py','--phase','score',*args)
        if read(manifest)['status']!='completed':raise ValueError('Incomplete arm: '+arm)
    def reclaim(model,out):
        model=model.resolve()
        if model.parent!=exports or not model.name.startswith('paired-'):raise ValueError('Unsafe derived export path')
        if read(out/'manifest.json')['status']!='completed':raise ValueError('Do not reclaim unfinished export')
        if not model.exists():
            if not read(out/'merge-receipt.json')['passed']:raise ValueError('Missing preserved export receipt')
            return
        receipt=read(model/'merge-receipt.json')
        if not receipt['passed']:raise ValueError('Invalid export')
        # The identity also embeds this receipt. Final adapters have verified local backups.
        shutil.copy2(model/'merge-receipt.json',out/'merge-receipt.json')
        shutil.rmtree(model)
    base=a.base_output.resolve()
    evaluate('base',a.base_export,base)
    reclaim(a.base_export,base)
    cpt_export=exports/'paired-cpt-native'
    cpt=outputs/'cpt-native'
    cpt_complete=(cpt/'manifest.json').exists() and read(cpt/'manifest.json')['status']=='completed'
    if not cpt_complete and not (cpt_export/'merge-receipt.json').exists():
        run('cpt-export','scripts/evaluation/merge_lfm25_sft.py',
            '--adapter',EXP/'results-local/paired-card-v01/cpt/bf16/train/run-01/adapter','--output',cpt_export)
    evaluate('cpt',cpt_export,cpt)
    reclaim(cpt_export,cpt)
    for arm,source in [('original','model'),('lfm3','comparator')]:
        evaluate(arm,cfg[source]['repo'],outputs/arm,cfg[source]['revision'])
    run('compare','scripts/evaluation/compare_lfm25_card.py','--base',base,'--cpt',cpt,
        '--original',outputs/'original','--lfm3',outputs/'lfm3','--output',outputs/'comparison-four')
    print('Four-arm comparison completed',flush=True)

if __name__=='__main__':main()
