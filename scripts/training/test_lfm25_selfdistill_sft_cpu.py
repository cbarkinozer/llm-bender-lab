"""Controls for native LFM2.5 tool validation in the self-distill builder."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts/datasets'))
from prepare_lfm25_selfdistill_sft import native_row, rows, SOURCE_DIR


class Controls(unittest.TestCase):
    def setUp(self):
        self.row = next(r for r in rows(SOURCE_DIR/'train.jsonl') if r.get('tools'))
        self.content = self.row['completion'][0]['content']

    def set(self, text):
        self.row['completion'][0]['content'] = text

    def test_native_tool_text_and_reasoning_are_kept_verbatim(self):
        original = copy.deepcopy(self.row)
        result = native_row(self.row)
        self.assertEqual(original, self.row)
        self.assertEqual(result['completion'], original['completion'])
        self.assertNotIn('chat_template_kwargs', result)

    def test_lfm3_xml_fails(self):
        self.set('<tool_call>unparsed</tool_call>')
        with self.assertRaisesRegex(ValueError, 'Unsupported tool syntax'):
            native_row(self.row)

    def test_wrong_numeric_type_fails(self):
        self.set(self.content.replace('=200', "='200'"))
        with self.assertRaisesRegex(ValueError, 'type mismatch'):
            native_row(self.row)

    def test_unknown_argument_fails(self):
        self.set(self.content.replace('original_price=', 'unknown='))
        with self.assertRaisesRegex(ValueError, 'Unknown/duplicate'):
            native_row(self.row)

    def test_missing_required_argument_fails(self):
        self.set(self.content.replace('original_price=200, ', ''))
        with self.assertRaisesRegex(ValueError, 'Missing required'):
            native_row(self.row)

    def test_unknown_tool_fails(self):
        self.set(self.content.replace('calculate_discount(', 'other_tool('))
        with self.assertRaisesRegex(ValueError, 'Unknown tool'):
            native_row(self.row)

    def test_tag_in_content_fails(self):
        self.set('<think>x</think>' + self.content)
        with self.assertRaisesRegex(ValueError, 'tag inside content'):
            native_row(self.row)


if __name__ == '__main__':
    unittest.main()
