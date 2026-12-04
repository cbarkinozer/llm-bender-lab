"""Negative controls for native tool scoring and cross-architecture rendering."""
import unittest
from lfm25_card_suite import native_calls, render, score_record

class Controls(unittest.TestCase):
    def test_literals_and_parallel_calls(self):
        calls=native_calls("<|tool_call_start|>[f(x=2, y=True), g(items=['a', 3])]<|tool_call_end|>")
        self.assertEqual(calls,[('f',{'x':2,'y':True}),('g',{'items':['a',3]})])

    def test_dotted_tool_names(self):
        calls=native_calls('<|tool_call_start|>[finance.loan.calc(rate=0.05)]<|tool_call_end|>')
        self.assertEqual(calls,[('finance.loan.calc',{'rate':0.05})])
        with self.assertRaises(ValueError):
            native_calls('<|tool_call_start|>[x[0].calc(rate=1)]<|tool_call_end|>')

    def test_code_and_expansion_rejected(self):
        for body in ["[__import__('os').system(command='id')]","[f(x=evil())]","[f(**args)]","[f(x=1,x=2)]"]:
            with self.assertRaises((ValueError,SyntaxError)):
                native_calls('<|tool_call_start|>'+body+'<|tool_call_end|>')

    def test_wrong_native_arguments_do_not_score(self):
        tools=[dict(name='f',parameters=dict(type='object',properties={'x':{'type':'integer'}},required=['x']))]
        job=dict(family='toolcall',tools=tools,gold_calls=[{'f':{'x':[2]}}])
        good=score_record(job,'','<|tool_call_start|>[f(x=2)]<|tool_call_end|>',None,False,None)
        bad=score_record(job,'','<|tool_call_start|>[f(x=True)]<|tool_call_end|>',None,False,None)
        self.assertTrue(good['correct']);self.assertFalse(bad['correct'])

    def test_moe_mode_is_explicit_prefill(self):
        class Tokenizer:
            def apply_chat_template(self,messages,**kwargs):
                self.kwargs=kwargs
                return 'assistant\n'
        tok=Tokenizer()
        self.assertEqual(render(tok,[],None,'off',False),'assistant\n<think></think>')
        self.assertNotIn('enable_thinking',tok.kwargs)
        self.assertEqual(render(tok,[],None,'on',False),'assistant\n')
        render(tok,[],None,'off',True)
        self.assertFalse(tok.kwargs['enable_thinking'])

if __name__=='__main__': unittest.main()
