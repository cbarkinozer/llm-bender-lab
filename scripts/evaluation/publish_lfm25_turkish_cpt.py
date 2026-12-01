"""Build an allowlisted adapter release and optionally create/upload a PRIVATE HF repo."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from publish_lfm3_turkish_cpt import credential

ROOT = Path(__file__).resolve().parents[2]
BASE = 'LiquidAI/LFM2.5-8B-A1B'
REV = 'dd83f5cb02aa2938b66bba9a9998d38d0517c1f3'
REPO = 'cbarkinozer/LFM2.5-8B-A1B-Turkish-CPT'


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(8*1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--upload', action='store_true')
    a = p.parse_args()
    from huggingface_hub import HfApi, ModelCard, hf_hub_download
    from huggingface_hub.errors import RepositoryNotFoundError
    from safetensors import safe_open
    import numpy as np

    exp = ROOT/'experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt'
    source = exp/'results-local/cloud-final-train/adapter'
    out = exp/'preparation-local/hf-private-v01'
    out.mkdir(parents=True, exist_ok=False)
    cfg = read(exp/'config.yaml')
    train = read(exp/'training-results.json')
    results = read(exp/'screen100-results.json')
    assert cfg['model']['repo'] == BASE and cfg['model']['revision'] == REV
    assert train['training']['passed'] and results['completion']['completed']
    api = HfApi(token=credential(ROOT))
    user = api.whoami()
    assert user['name'] == REPO.split('/')[0], 'Unexpected HF account'
    print('Authenticated as '+user['name'], flush=True)
    reference = api.model_info('cbarkinozer/LFM3-1.7B-Turkish-CPT')
    print('Reference card metadata: '+json.dumps(reference.card_data.to_dict()), flush=True)
    upstream = api.model_info(BASE, revision=REV)
    for item in upstream.siblings:
        if item.rfilename.upper() in ('LICENSE','NOTICE'):
            cached = hf_hub_download(BASE, item.rfilename, revision=REV, token=api.token)
            shutil.copyfile(cached, out/item.rfilename)
    assert (out/'LICENSE').exists()
    weight = source/'adapter_model.safetensors'
    weight_sha = sha(weight)
    assert weight_sha == train['artifact_recovery']['files']['adapter/adapter_model.safetensors']['sha256']
    count, parameters = 0, 0
    with safe_open(weight, framework='np') as tensors:
        for key in tensors.keys():
            value = tensors.get_tensor(key)
            assert value.ndim == 2 and np.isfinite(value).all(), key
            assert 'lora_' in key, key
            count += 1
            parameters += value.size
    assert parameters == 217710592, 'Adapter parameter count differs'
    shutil.copyfile(weight, out/weight.name)
    adapter = read(source/'adapter_config.json')
    assert adapter['base_model_name_or_path'] == BASE and adapter['r'] == 32 and adapter['use_rslora']
    assert adapter['lora_B_layout'] == 'rank_major'
    adapter['revision'] = REV
    write(out/'adapter_config.json', adapter)
    for name in ('tokenizer.json','tokenizer_config.json','chat_template.jinja'):
        shutil.copyfile(source/name, out/name)
    shutil.copyfile(exp/'model-card.md', out/'README.md')
    notice = ('Independent Turkish raw-text CPT QLoRA adapter by cbarkinozer.\n'
        'Original model: Liquid AI, Inc., '+BASE+', revision '+REV+'.\n'
        'No affiliation with or endorsement by Liquid AI is implied.\n'
        'Modified files: adapter_model.safetensors contains trained Turkish CPT adapter weights.\n'
        'adapter_config.json additionally pins the original model revision; tensors are unchanged.\n'
        'Tokenizer assets are those saved with the evaluated adapter. Documentation and summaries added.\n'
        'No base weights, optimizer states, raw corpora or benchmark transcripts are distributed.\n')
    existing = (out/'NOTICE').read_text(encoding='utf-8')+'\n' if (out/'NOTICE').exists() else ''
    (out/'NOTICE').write_text(existing+notice, encoding='utf-8')
    report_keys = ('status','language','generation','lfm25_grammar_before','lfm25_grammar_after',
        'lfm3_reference','writing_before','writing_after','limitations','result_sha256')
    write(out/'evaluation/results.json', {k:results[k] for k in report_keys})
    write(out/'evaluation/protocol.json', dict(model=cfg['model'], generation=cfg['evaluation']['generation'],
        context_length=cfg['evaluation']['context_length'], packets=cfg['evaluation']['packets'],
        selected_ids=results['provenance']['selected_ids'], seed_policy='3407 + original500 index',
        completed=results['completion']))
    write(out/'reproducibility/recipe.json', dict(model=cfg['model'], training=cfg['training'],
        upstream_commits=cfg['upstream_commits'], data=read(exp/'corpus-statistics.json')))
    manifest = read(exp/'results-local/cloud-final-train/run-manifest.json')
    write(out/'reproducibility/runtime.json', manifest['environment'])
    write(out/'reproducibility/training-summary.json', dict(completion=train['training'],
        actual_exposure=train['actual_exposure']))
    shutil.copyfile(exp/'requirements-gpu.txt', out/'reproducibility/requirements-gpu.txt')
    write(out/'reproducibility/release.json', dict(repo=REPO, private=True, base=BASE, revision=REV,
        source_commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        build_script_sha256=sha(Path(__file__)), model_card_sha256=sha(exp/'model-card.md'),
        adapter_sha256=weight_sha, adapter_tensors=count, adapter_parameters=parameters,
        validation='Finite tensors/shapes/hashes verified locally; final adapter reloaded/evaluated on GPU before publication; no fresh GPU reload from uploaded repo.'))
    payload = sorted(f for f in out.rglob('*') if f.is_file())
    allowed = {'LICENSE','NOTICE','README.md','adapter_model.safetensors','adapter_config.json',
        'tokenizer.json','tokenizer_config.json','chat_template.jinja','evaluation/results.json',
        'evaluation/protocol.json','reproducibility/recipe.json','reproducibility/runtime.json',
        'reproducibility/training-summary.json','reproducibility/requirements-gpu.txt','reproducibility/release.json'}
    assert {f.relative_to(out).as_posix() for f in payload} == allowed
    checksums = {f.relative_to(out).as_posix(): sha(f) for f in payload}
    (out/'SHA256SUMS').write_text(''.join(v+'  '+k+'\n' for k,v in checksums.items()),encoding='utf-8')
    ModelCard.load(out/'README.md').validate()
    print(json.dumps(dict(prepared=str(out), files=len(payload)+1, tensors=count, parameters=parameters)), flush=True)
    if not a.upload:
        return
    try:
        api.repo_info(REPO, repo_type='model')
    except RepositoryNotFoundError:
        api.create_repo(REPO, repo_type='model', private=True)
    else:
        raise RuntimeError('Repository already exists; refusing to overwrite an existing release')
    assert api.repo_info(REPO, repo_type='model').private, 'Repository is not private'
    commit = api.upload_folder(repo_id=REPO, repo_type='model', folder_path=out,
        commit_message='Add Turkish 100M-token MoE QLoRA CPT research adapter and evaluation card')
    remote = api.model_info(REPO, revision=commit.oid, files_metadata=True)
    assert remote.private
    remote_files = {s.rfilename: s for s in remote.siblings}
    assert set(remote_files) == allowed | {'SHA256SUMS','.gitattributes'}
    assert remote_files['adapter_model.safetensors'].lfs.sha256 == weight_sha
    for name in ('README.md','adapter_config.json','SHA256SUMS'):
        fetched = Path(hf_hub_download(REPO,name,revision=commit.oid,token=api.token))
        assert sha(fetched) == sha(out/name), name
    write(exp/'private-release.json', dict(repo=REPO,url='https://huggingface.co/'+REPO,
        private=True,commit=commit.oid,adapter_sha256=weight_sha,files=sorted(remote_files),
        metadata_and_weight_hash_verified=True,source_commit=read(out/'reproducibility/release.json')['source_commit']))
    print(json.dumps(dict(published=REPO,private=True,commit=commit.oid,verified=True)),flush=True)


if __name__ == '__main__':
    main()
