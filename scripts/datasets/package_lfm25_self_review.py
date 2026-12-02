"""Package completed raw training targets into a representative pilot and four parts."""
import argparse
from collections import defaultdict, deque
import hashlib
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    original = a.input.read_bytes()
    rows = [json.loads(s) for s in original.decode('utf-8').split('\n') if s.strip()]
    assert len(rows) == 2624 and len({r['id'] for r in rows}) == 2624
    groups = defaultdict(deque)
    for row in rows:
        groups[(row.get('category', ''), row.get('lang', ''))].append(row)
    ordered = []
    while any(groups.values()):
        for key in sorted(groups):
            if groups[key]:
                ordered.append(groups[key].popleft())
    a.output.mkdir(parents=True, exist_ok=False)
    def save(name, data):
        path = a.output/name
        path.write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in data), encoding='utf-8', newline='\n')
        return dict(rows=len(data), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    files = {'pilot-10.jsonl': save('pilot-10.jsonl', ordered[:10])}
    for i in range(4):
        name = f'part-{i+1:02d}.jsonl'
        files[name] = save(name, ordered[i*656:(i+1)*656])
    manifest = dict(source_sha256=hashlib.sha256(original).hexdigest(), total=2624,
                    files=files, pilot_ids=[r['id'] for r in ordered[:10]],
                    policy='Pilot is the first 10 records of part 1; reuse approved pilot edits, never duplicate them. Each part requires owner review before proceeding.')
    (a.output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(manifest))


if __name__ == '__main__':
    main()
