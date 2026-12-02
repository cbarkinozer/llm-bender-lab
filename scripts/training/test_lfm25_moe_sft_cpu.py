"""Controls for cross-model tool conversion; run with the real-tokenizer audit."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts/datasets'))
from prepare_lfm25_moe_sft import native_row, rows, SOURCE


class Controls(unittest.TestCase):
    def setUp(self):
        self.row = next(r for r in rows(SOURCE) if r.get('tools'))

    def test_real_tool_is_typed_and_reasoning_is_preserved(self):
        original = copy.deepcopy(self.row)
        result = native_row(self.row)
        self.assertEqual(original,self.row)
        target = result['completion'][0]
        self.assertEqual(target['content'],'')
        self.assertEqual(target['thinking'],original['completion'][0]['thinking'])
        self.assertEqual(target['tool_calls'][0]['function']['arguments'],
                         {'original_price':200,'discount_percentage':20})
        self.assertNotIn('chat_template_kwargs',result)

    def test_unparsed_xml_fails_instead_of_training_wrong_syntax(self):
        self.row['completion'][0]['content'] = '<tool_call>unparsed</tool_call>'
        with self.assertRaisesRegex(ValueError,'Unsupported tool syntax'):
            native_row(self.row)

    def test_wrong_numeric_type_fails(self):
        self.row['completion'][0]['content'] = self.row['completion'][0]['content'].replace('\n200\n','\n"200"\n')
        with self.assertRaisesRegex(ValueError,'type mismatch'):
            native_row(self.row)

    def test_unknown_argument_fails(self):
        self.row['completion'][0]['content'] = self.row['completion'][0]['content'].replace('parameter=original_price','parameter=unknown')
        with self.assertRaisesRegex(ValueError,'Unknown/duplicate'):
            native_row(self.row)


if __name__ == '__main__':
    unittest.main()
