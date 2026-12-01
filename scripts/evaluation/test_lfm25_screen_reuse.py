"""CPU controls: screening reuses only identical rows/seeds and never regenerates them."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lfm25_moe_quality as quality


class ReuseControls(unittest.TestCase):
    def run_screen(self, output, wrong_seed=False):
        rows = dict(cetvel=[dict(id='a', task='qa'), dict(id='b', task='qa')],
            writing=[dict(id='w', prompt='Write')], turblimp=[])
        reuse = {'b': dict(rows['cetvel'][1], seed=42 if wrong_seed else 43,
            raw_output='answer', finish_reason='eos', thinking_closed=None)}
        reuse['w'] = dict(rows['writing'][0], seed=42, raw_output='writing',
            finish_reason='eos', thinking_closed=None)
        cfg = dict(model={'repo': 'test'}, evaluation=dict(packets={}, context_length=100,
            generation=dict(max_new_tokens=10, seed=42)))
        model = SimpleNamespace(generation_config=SimpleNamespace(eos_token_id=99))
        modules = dict(torch=SimpleNamespace(), transformers=SimpleNamespace(set_seed=lambda _: None),
            score_cetvel_generation=SimpleNamespace(SCORERS={'qa': lambda xs: {'count': len(xs)}}),
            score_lfm3_writing_probe=SimpleNamespace(check=lambda *_: None))
        with patch.dict(sys.modules, modules), patch.object(quality, 'packets', return_value=rows):
            return quality.run_quality_suite(model, None, cfg, output, ['b'], reuse,
                dict(count=1600, macro_accuracy=0.5))

    def test_original_index_seed_and_complete_reuse_without_model_generation(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / 'screen'
            result = self.run_screen(out)
            self.assertTrue(result['completed'])
            row = json.loads((out / 'cetvel/answers.jsonl').read_text())
            self.assertEqual(row['seed'], 43)
            manifest = json.loads((out / 'manifest.json').read_text())
            self.assertEqual(manifest['selected_cetvel_ids'], ['b'])
            self.assertEqual(manifest['count'], 2)

    def test_wrong_seed_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'Reused output identity differs'):
                self.run_screen(Path(temp) / 'screen', wrong_seed=True)

    def test_comparison_rejects_different_screening_cohorts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = dict(model={}, packets={}, generation={}, eos_ids=[99], native_template=True,
                status='completed', selected_cetvel_ids=['a'], seed_policy='original index')
            for label, ids in [('base', ['a']), ('candidate', ['b'])]:
                directory = root / label
                directory.mkdir()
                (directory / 'manifest.json').write_text(json.dumps(dict(manifest, selected_cetvel_ids=ids)))
            with self.assertRaisesRegex(ValueError, 'screening cohorts'):
                quality.compare(root/'base', root/'candidate', root/'comparison')


if __name__ == '__main__':
    unittest.main()
