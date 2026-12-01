"""Create a private, secret-free Linux launch bundle, including protected eval packets."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--include-corpus', action='store_true', help='Include frozen corpus and review, avoiding a cloud rebuild')
    a = p.parse_args()
    if a.output.exists():
        raise ValueError('Refusing to overwrite an existing bundle')
    files = [
        'AGENTS.md', 'docs/finetuning-playbook.md', 'docs/dataset-guide.md',
        'docs/evaluation-guide.md', 'docs/environment-setup-gotchas.md',
        'docs/experiment-guide.md', 'docs/reproducibility.md',
        'scripts/datasets/prepare_lfm3_cpt.py', 'scripts/datasets/prepare_lfm25_moe_cpt.py',
        'scripts/datasets/curate_lfm25_moe_cpt.py', 'scripts/datasets/audit_lfm25_moe_eval_leakage.py',
        'scripts/evaluation/lfm25_moe_quality.py', 'scripts/evaluation/score_cetvel_generation.py',
        'scripts/evaluation/score_lfm3_writing_probe.py', 'scripts/evaluation/lfm3_eval_v2_scoring.py',
        'experiments/turkish-capability/lfm3-1.7b/eval-v2/writing-prompts-tr.jsonl',
        'scripts/training/run_lfm25_moe_cpt.py', 'scripts/training/test_lfm25_moe_cpt_cpu.py',
        'scripts/training/package_lfm25_moe_cpt.py',
        'experiments/turkish-capability/lfm2.5-8b-a1b/README.md',
        'experiments/turkish-capability/lfm2.5-8b-a1b/exp-000-baseline/README.md',
        'experiments/turkish-capability/lfm2.5-8b-a1b/exp-000-baseline/config.yaml',
        'experiments/turkish-capability/lfm3-1.7b/exp-000-baseline/cpt-data-manifest-v02.json',
        'experiments/turkish-capability/lfm3-1.7b/exp-000-baseline/data-local/questions-500.jsonl',
        'experiments/turkish-capability/lfm3-1.7b/exp-000-baseline/data-local/turblimp-1600.jsonl',
    ]
    exp = 'experiments/turkish-capability/lfm2.5-8b-a1b/exp-001-qlora-cpt'
    files += [f'{exp}/{name}' for name in ('README.md', 'config.yaml', 'model-config.json', 'notebook-review.json', 'requirements-gpu.txt', 'setup.sh', 'corpus-curation-v02.json', 'corpus-statistics.json', 'cpu-tokenizer-check.json', 'cpu-packing-full.json')]
    if a.include_corpus:
        cfg = json.loads((ROOT / exp / 'config.yaml').read_text(encoding='utf-8'))
        corpus = f"{exp}/{cfg['data']['corpus']}"
        manifest_path = ROOT / corpus / 'manifest.json'
        corpus_manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        review_path = f"{exp}/{cfg['data']['sample_review']}"
        review = json.loads((ROOT / review_path).read_text(encoding='utf-8'))
        if not review.get('passed') or review.get('manifest_sha256') != hashlib.sha256(manifest_path.read_bytes()).hexdigest():
            raise ValueError('A completed corpus and matching sample review are required')
        for name, expected in corpus_manifest['files'].items():
            path = f'{corpus}/{name}'
            if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != expected:
                raise ValueError('Frozen corpus mismatch: ' + name)
            files.append(path)
        leakage_path = f'{exp}/data-local/evaluation-leakage-audit.json'
        leakage = json.loads((ROOT / leakage_path).read_text(encoding='utf-8'))
        if not leakage['passed'] or leakage['corpus_manifest_sha256'] != review['manifest_sha256'] or leakage['packets'] != cfg['evaluation']['packets']:
            raise ValueError('Need the matching evaluation leakage audit')
        files += [f'{corpus}/manifest.json', review_path, leakage_path]
    manifest = dict(git_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
        git_status=subprocess.check_output(['git', 'status', '--short'], cwd=ROOT, text=True),
        relevant_git_diff=subprocess.check_output(['git', 'diff', 'HEAD', '--', *files], cwd=ROOT, text=True, encoding='utf-8'),
        redistribution='Private launch transfer only; includes protected evaluation text, never train on it', files={})
    manifest['git_dirty'] = bool(manifest['git_status'])
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(a.output, 'w:gz') as archive:
        for name in files:
            blob = (ROOT / name).read_bytes()
            # Normalize executable scripts to LF before packaging on Windows.
            if name.endswith('.sh'):
                blob = blob.replace(b'\r\n', b'\n')
            manifest['files'][name] = hashlib.sha256(blob).hexdigest()
            item = tarfile.TarInfo(name)
            item.size = len(blob)
            item.mode = 0o755 if name.endswith('.sh') else 0o644
            archive.addfile(item, io.BytesIO(blob))
        blob = (json.dumps(manifest, indent=2) + '\n').encode()
        item = tarfile.TarInfo('SOURCE-BUNDLE.json')
        item.size = len(blob)
        archive.addfile(item, io.BytesIO(blob))
    # Reopen and verify all packaged bytes; paths are an explicit allowlist.
    with tarfile.open(a.output, 'r:gz') as archive:
        for name, expected in manifest['files'].items():
            if hashlib.sha256(archive.extractfile(name).read()).hexdigest() != expected:
                raise ValueError('Bundle verification failed: ' + name)
    receipt = dict(path=str(a.output.resolve()), bytes=a.output.stat().st_size,
        sha256=hashlib.sha256(a.output.read_bytes()).hexdigest(), file_count=len(files), verified=True)
    a.output.with_suffix(a.output.suffix + '.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    main()
