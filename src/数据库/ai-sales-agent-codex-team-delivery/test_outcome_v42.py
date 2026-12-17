import copy
import json
import os
import unittest
from unittest.mock import patch
from agent_b import outcome_agent as agent
from run_ablation import summarize, roc_auc_win


def snapshot():
    return {'case_id':'synthetic','seq':1,'context':{'stage':'需求确认'},
            'risks':{c:{'status':'absent','level':'low','claim':'','evidence':[],'gaps':[]} for c in agent.REQUIRED_CATS}}


def reply(label='停滞'):
    return {'pred_outcome':label,'prob_win':0.37,'confidence':'medium','drivers':[0]}


class Response:
    def __init__(self, value): self.value=value
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self):
        return json.dumps({'choices':[{'message':{'content':json.dumps(self.value)}}]}).encode()


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'OUTCOME_MODE':'hybrid','OUTCOME_ALLOW_RULE_FALLBACK':'0','OUTCOME_PROMPT_VARIANT':'baseline','LLM_API_KEY':'offline-test'})
        self.env.start();self.addCleanup(self.env.stop)
        self.cache=patch.object(agent,'_CACHE',{});self.cache.start();self.addCleanup(self.cache.stop)
        self.write=patch.object(agent,'_save_cache');self.write.start();self.addCleanup(self.write.stop)
        self.sleep=patch.object(agent.time,'sleep');self.sleep.start();self.addCleanup(self.sleep.stop)
        self.net=patch.object(agent.urllib.request,'urlopen',side_effect=AssertionError('Unexpected network'))
        self.net.start();self.addCleanup(self.net.stop)

    def test_model_can_override_top_two_and_payload_is_risk_only(self):
        s=snapshot();scorer=agent._score_outcomes(s)
        label=next(c for c in agent.OUTCOME_LIST if c not in scorer['top2_candidates'])
        with patch.object(agent.urllib.request,'urlopen',return_value=Response(reply(label))) as request:
            result=agent.predict_outcome(s)
            self.assertEqual(result['pred_outcome'],label)
            self.assertEqual(result['source'],'hybrid_llm')
            body=json.loads(request.call_args.args[0].data)
            payload=json.loads(body['messages'][1]['content'])
            self.assertEqual(set(payload),{'reference_scores','reference_top1','context','risks','facts'})
            self.assertNotIn('truth',payload)
            self.assertEqual(payload['risks'],s['risks'])
            second=agent.predict_outcome(s)
            self.assertEqual(second['llm_origin'],'cache')
            self.assertEqual(request.call_count,1)

    def test_invalid_model_returns_retry_then_error(self):
        bad=[[], {'pred_outcome':[]}, dict(reply(),prob_win=True),dict(reply(),prob_win=float('nan')),
             dict(reply(),prob_win=float('inf')),dict(reply(),prob_win='0.7'),dict(reply(),drivers=[]),
             dict(reply(),drivers=[999]),dict(reply(),drivers=[False])]
        for value in bad:
            with self.subTest(value=value),patch.object(agent.urllib.request,'urlopen',return_value=Response(value)) as request:
                with self.assertRaises(agent.LLMError):agent.predict_outcome(snapshot())
                self.assertEqual(request.call_count,3)

    def test_bad_mode_cannot_silently_use_rules(self):
        os.environ['OUTCOME_MODE']='hybird'
        with self.assertRaises(ValueError):agent.predict_outcome(snapshot())

    def test_missing_key_fails_without_network(self):
        os.environ['LLM_API_KEY']=''
        with self.assertRaises(agent.LLMError) as error:agent.predict_outcome(snapshot())
        self.assertEqual(error.exception.reason,'missing_api_key')

    def test_explicit_fallback_not_counted_as_model_score(self):
        os.environ['OUTCOME_ALLOW_RULE_FALLBACK']='1'
        with patch.object(agent,'_call_llm',side_effect=agent.LLMError('timeout',3)):
            s=snapshot();result=agent.predict_outcome(s)
        row={'truth':result['pred_outcome'],'scorer':agent._score_outcomes(s),'prediction':result,'api_attempts':3,'failure_reason':'timeout'}
        report=summarize([row],'hybrid',0)
        self.assertEqual(report['rule_fallbacks'],1)
        self.assertIsNone(report['model_success_metrics'])
        self.assertEqual(report['overall_system_metrics']['acc'],1)

    def test_all_failures_have_no_scores(self):
        row={'truth':'赢单','scorer':agent._score_outcomes(snapshot()),'prediction':None,'failure_reason':'timeout','api_attempts':3}
        report=summarize([row],'hybrid',0)
        self.assertIsNone(report['overall_system_metrics'])
        self.assertIsNone(report['model_success_metrics'])
        self.assertEqual(report['failed'],1)

    def test_absent_high_not_counted_as_active(self):
        s=snapshot();before=agent._score_outcomes(s)
        s['risks']['budget']['level']='high'
        after=agent._score_outcomes(s)
        self.assertEqual(before['score_breakdown'],after['score_breakdown'])

    def test_auc_single_class_is_undefined(self):
        self.assertIsNone(roc_auc_win(['赢单'],[.8]))
        self.assertEqual(roc_auc_win(['赢单','丢单'],[.8,.2]),1)

    def test_distribution_consistency(self):
        valid = dict(reply('停滞'), prob_win=.1,
                     outcome_probabilities={'赢单':.1,'丢单':.1,'停滞':.6,'暂停':.1,'延期':.1})
        facts = agent.supported_drivers(snapshot()['risks'])
        result = agent._validate_model_reply(valid, facts, True)
        self.assertEqual(result['pred_outcome'], '停滞')
        invalid = [dict(valid, pred_outcome='赢单'), dict(valid, prob_win=.8),
                   dict(valid, outcome_probabilities={'赢单':1}),
                   dict(valid, outcome_probabilities=dict(valid['outcome_probabilities'], 停滞=.9))]
        for item in invalid:
            with self.subTest(item=item), self.assertRaises(ValueError):
                agent._validate_model_reply(item, facts, True)

    def test_distribution_cache_keeps_model_probabilities(self):
        os.environ['OUTCOME_PROMPT_VARIANT'] = 'distribution'
        valid = dict(reply('停滞'), prob_win=.1,
                     outcome_probabilities={'赢单':.1,'丢单':.1,'停滞':.6,'暂停':.1,'延期':.1})
        with patch.object(agent.urllib.request,'urlopen',return_value=Response(valid)) as request:
            first = agent.predict_outcome(snapshot())
            second = agent.predict_outcome(snapshot())
            self.assertEqual(first['outcome_probabilities'],second['outcome_probabilities'])
            self.assertEqual(request.call_count,1)


if __name__=='__main__':unittest.main()
