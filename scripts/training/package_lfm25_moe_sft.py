"""Private allowlisted GPU bundle: prepared SFT/evaluation data, no weights/secrets."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parents[2]
DEFAULT_EXP='experiments/turkish-capability/lfm2.5-8b-a1b/exp-002-cpt-sft'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--exp',default=DEFAULT_EXP,help='Experiment directory relative to the repository root')
    a=p.parse_args()
    EXP=Path(a.exp).as_posix().rstrip('/')
    if a.output.exists():
        raise ValueError('Preserve the existing bundle')
    cfg=json.loads((ROOT/EXP/'config.json').read_text(encoding='utf-8'))
    files=['scripts/training/run_lfm25_moe_sft.py','scripts/training/run_lfm25_moe_cpt.py',
        'scripts/datasets/prepare_lfm25_moe_sft.py','scripts/evaluation/lfm25_moe_quality.py',
        'scripts/evaluation/compare_lfm25_sft.py','scripts/evaluation/score_cetvel_generation.py',
        'scripts/evaluation/score_lfm3_writing_probe.py','scripts/evaluation/lfm3_eval_v2_scoring.py',
        'scripts/datasets/prepare_lfm25_selfdistill_sft.py','scripts/datasets/prepare_lfm25_routed_sft.py','scripts/evaluation/merge_lfm25_sft.py',
        'scripts/evaluation/run_lfm25_card_vllm.py','scripts/evaluation/compare_lfm25_arms.py']
    files += [f'{EXP}/{name}' for name in ['README.md','config.json','data-audit.json','sample-review.json','setup.sh']]
    files += [f'{EXP}/{name}' for name in ['notebook-review.json','setup-eval.sh','run-gpu.sh'] if (ROOT/EXP/name).exists()]
    data_files=json.loads((ROOT/EXP/'data-local/manifest.json').read_text(encoding='utf-8'))['files']
    files += [f'{EXP}/data-local/{name}' for name in ['manifest.json',*data_files]]
    files += [v['path'] for v in cfg['evaluation']['packets'].values()]
    files += ['experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt/requirements-gpu.txt']
    paired=ROOT/EXP/'paired-card-v01.json'
    if paired.exists():
        protocol=json.loads(paired.read_text(encoding='utf-8'))
        files += [f'{EXP}/paired-card-v01.json','scripts/datasets/prepare_lfm25_card_protocol.py']
        files += ['scripts/evaluation/'+n for n in ['lfm25_card_suite.py','lfm3_belebele_eval.py',
            'lfm3_guard_eval.py','lfm3_eval_v2_scoring.py']]
        files += [v['path'] for v in protocol['packets'].values()]
        files += list(protocol['vendor_files'])
    screen=cfg.get('screen_protocol')
    if screen:
        # Frozen screening requests plus completed reference arms for the paired comparison.
        protocol=json.loads((ROOT/screen['path']).read_text(encoding='utf-8'))
        files += [screen['path']]+[v['path'] for v in protocol['packets'].values()]+list(protocol['vendor_files'])
        for ref in screen['reference_results'].values():
            if json.loads((ROOT/ref/'manifest.json').read_text(encoding='utf-8'))['status']!='completed':
                raise ValueError('Reference result incomplete: '+ref)
            files += [f.relative_to(ROOT).as_posix() for f in sorted((ROOT/ref).rglob('*')) if f.is_file()]
    data=json.loads((ROOT/EXP/'data-local/manifest.json').read_text(encoding='utf-8'))
    for name,expected in data['files'].items():
        if hashlib.sha256((ROOT/EXP/'data-local'/name).read_bytes()).hexdigest()!=expected:
            raise ValueError('Prepared data changed')
    record=dict(git_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        git_status=subprocess.check_output(['git','status','--short'],cwd=ROOT,text=True),
        purpose='Private host transfer; protected evaluation data must never enter training',files={})
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with tarfile.open(a.output,'w:gz') as archive:
        for name in sorted(set(files)):
            blob=(ROOT/name).read_bytes()
            if name.endswith('.sh'): blob=blob.replace(b'\r\n',b'\n')
            record['files'][name]=hashlib.sha256(blob).hexdigest()
            info=tarfile.TarInfo(name);info.size=len(blob);info.mode=0o755 if name.endswith('.sh') else 0o644
            archive.addfile(info,io.BytesIO(blob))
        blob=(json.dumps(record,indent=2)+'\n').encode()
        info=tarfile.TarInfo('SOURCE-BUNDLE.json');info.size=len(blob)
        archive.addfile(info,io.BytesIO(blob))
    with tarfile.open(a.output,'r:gz') as archive:
        for name,expected in record['files'].items():
            if hashlib.sha256(archive.extractfile(name).read()).hexdigest()!=expected:
                raise ValueError('Archive integrity failure')
    receipt=dict(sha256=hashlib.sha256(a.output.read_bytes()).hexdigest(),bytes=a.output.stat().st_size,verified=True)
    a.output.with_suffix(a.output.suffix+'.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt))


if __name__=='__main__':
    main()
