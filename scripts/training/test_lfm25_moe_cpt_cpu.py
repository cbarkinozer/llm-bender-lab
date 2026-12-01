"""CPU controls for data boundaries/masking and leakage filters; no model scores."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/datasets'))
sys.path.insert(0, str(ROOT / 'scripts/training'))
sys.path.insert(0, str(ROOT / 'scripts/evaluation'))
from prepare_lfm25_moe_cpt import OverlapIndex, web_filter
from run_lfm25_moe_cpt import pack_documents
from lfm25_moe_quality import final_answer


class TokenizerControl:
    eos_token_id = 99
    pad_token_id = 0
    def __call__(self, text, **kwargs):
        return {'input_ids': [int(n) for n in text.split()]}


class Controls(unittest.TestCase):
    def test_wrapped_eos_and_tail_mask_preserve_every_token(self):
        blocks = list(pack_documents([{'text': '1 2 3'}, {'text': '4 5'}], TokenizerControl(), 5))
        self.assertEqual(blocks[0]['input_ids'], [1, 2, 3, 99, 4])
        self.assertEqual(blocks[1]['input_ids'], [5, 99, 0, 0, 0])
        self.assertEqual(blocks[1]['labels'], [5, 99, -100, -100, -100])
        self.assertEqual(blocks[1]['attention_mask'], [1, 1, 0, 0, 0])
        self.assertEqual(sum(x != -100 for b in blocks for x in b['labels'][1:]), 5)

    def test_frozen_token_count_mismatch_fails(self):
        with self.assertRaisesRegex(ValueError, 'count differs'):
            list(pack_documents([{'text': '1 2 3', 'raw_tokens': 2}], TokenizerControl(), 4))

    def test_singleton_tail_rebalanced_to_avoid_nan_loss(self):
        blocks = list(pack_documents([{'text': '1 2 3 4'}], TokenizerControl(), 4))
        self.assertEqual(blocks[0]['labels'], [1, 2, 3, -100])
        self.assertEqual(blocks[1]['labels'], [4, 99, -100, -100])
        self.assertTrue(all(any(v != -100 for v in b['labels'][1:]) for b in blocks))

    def test_protected_containment_and_independent_negative(self):
        index = OverlapIndex()
        text = 'the quiet scientist studied eleven unusual mineral samples in a mountain laboratory'
        index.add_protected(text)
        self.assertTrue(index.reject('introductory material ' + text + ' extra details'))
        self.assertFalse(index.reject('a gardener planted fragrant roses beside the sunny cottage yesterday'))

    def test_training_duplicate_detection(self):
        index = OverlapIndex()
        text = ' '.join('word' + str(i) for i in range(80))
        index.add_train(text)
        self.assertTrue(index.reject(text))
        self.assertTrue(index.reject(text + ' new ending words'))

    def test_spam_and_wrong_language_are_rejected(self):
        self.assertEqual(web_filter({'text': 'hello world'}), 'length_or_letters')
        doc = dict(text='A long sentence contains enough words to test the prose filter. ' * 20,
                   language='eng', language_score=.99, url='https://example.com/article')
        self.assertEqual(web_filter(doc), 'language')

    def test_reasoning_is_preserved_separately_from_scored_final_answer(self):
        self.assertEqual(final_answer('<think>reasoning</think>Merhaba<|im_end|>'), ('Merhaba', True))
        self.assertEqual(final_answer('<think>unfinished'), ('', False))
        self.assertEqual(final_answer('Merhaba<|im_end|>'), ('Merhaba', None))


if __name__ == '__main__':
    unittest.main()
