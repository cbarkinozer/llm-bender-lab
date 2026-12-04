"""Create the private LFM2.5-8B-A1B-Turkish-SFT model and dataset repos and upload only the ready files.

Model repo: model card + LICENSE (no weights or adapter yet). Dataset repo: card + data/train.jsonl
(exp-004 native training rows with the per-row target_source added). Reads HF_API_KEY from .env without printing it.
"""
import hashlib
import json
from pathlib import Path

from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / 'experiments/turkish-capability/lfm2.5-8b-a1b/exp-004-routed-mix-sft'
MODEL = 'cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT'
DATASET = 'cbarkinozer/LFM2.5-8B-A1B-Turkish-SFT-Dataset'
TRAIN_SHA = '5f64970adcc9c513488f74a179332cc717b99874c1328b07eb20a3b7925516e7'
LICENSE_SHA = '4d28ca14dedc0b3d0fcc2b3339f0e79931faa33874f3d24f522183a8fc70068c'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def token():
    for line in (ROOT / '.env').read_text(encoding='utf-8').splitlines():
        if line.startswith('HF_API_KEY='):
            value = line.split('=', 1)[1].strip().strip('"\'')
            if value:
                return value
    raise ValueError('Missing HF_API_KEY')


def build_train(out):
    src = EXP / 'data-local/native-train.jsonl'
    if sha(src) != TRAIN_SHA:
        raise ValueError('Training file changed')
    # split('\n'), not splitlines(): answers contain U+2028 and similar characters.
    load = lambda p: [json.loads(l) for l in p.read_text(encoding='utf-8').split('\n') if l.strip()]
    routing, rows = load(EXP / 'data-local/routing.jsonl'), load(src)
    if len(rows) != 2418 or [r['id'] for r in rows] != [r['id'] for r in routing]:
        raise ValueError('Rows and routing do not line up')
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('w', encoding='utf-8', newline='\n') as stream:
        for row, route in zip(rows, routing):
            stream.write(json.dumps(dict(row, target_source=route['target_source']), ensure_ascii=False) + '\n')
    return out


def ensure_private(api, repo, repo_type):
    if api.repo_exists(repo, repo_type=repo_type):
        if not api.repo_info(repo, repo_type=repo_type).private:
            raise ValueError('Repository exists and is public: ' + repo)
    else:
        api.create_repo(repo, repo_type=repo_type, private=True)
    if not api.repo_info(repo, repo_type=repo_type).private:
        raise ValueError('Repository is not private: ' + repo)


def main():
    api = HfApi(token=token())
    if api.whoami()['name'] != 'cbarkinozer':
        raise ValueError('Unexpected account')
    if sha(EXP / 'model-card/LICENSE') != LICENSE_SHA:
        raise ValueError('LICENSE is not the base model copy')
    staging = EXP / 'results-local/hf-staging'
    train = build_train(staging / 'dataset/data/train.jsonl')

    ensure_private(api, MODEL, 'model')
    for name in ['README.md', 'LICENSE']:
        api.upload_file(path_or_fileobj=str(EXP / 'model-card' / name), path_in_repo=name, repo_id=MODEL,
                        repo_type='model', commit_message='Private draft: ' + name)
    ensure_private(api, DATASET, 'dataset')
    api.upload_file(path_or_fileobj=str(EXP / 'dataset-card/README.md'), path_in_repo='README.md', repo_id=DATASET,
                    repo_type='dataset', commit_message='Private draft: dataset card')
    api.upload_file(path_or_fileobj=str(train), path_in_repo='data/train.jsonl', repo_id=DATASET,
                    repo_type='dataset', commit_message='Training rows (2,418)')

    receipt = dict(model=dict(repo=MODEL, private=api.repo_info(MODEL).private, files=api.list_repo_files(MODEL),
                              readme_sha256=sha(EXP / 'model-card/README.md')),
                   dataset=dict(repo=DATASET, private=api.repo_info(DATASET, repo_type='dataset').private,
                                files=api.list_repo_files(DATASET, repo_type='dataset'),
                                readme_sha256=sha(EXP / 'dataset-card/README.md'), train_sha256=sha(train)))
    (staging / 'upload-receipt.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
