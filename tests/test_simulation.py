import unittest
from copy import deepcopy
from co.simulate import FixedPolicy, ROOT, load, run
from co.simulation import Environment, replay


def example(kind='public'):
    return load(ROOT/f'examples/frozen-{kind}.json'),load(ROOT/f'examples/run-{kind}.json')


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.task,self.profile=example()
        self.env=Environment(self.task,self.profile['setup'],'manual-test',31)

    def lock(self,env=None):
        env=env or self.env
        for actor in env.active:
            choices=env.observe(actor)['actions']
            self.assertEqual(env.submit(actor,env.round,choices[0] if choices else '@pass'),'locked')

    def test_barrier_and_retry(self):
        env=self.env
        initial=env.global_state()
        self.assertEqual(env.submit('agent-d11',1,'request'),'locked')
        self.assertEqual(env.submit('agent-d11',1,'request'),'already-locked')
        self.assertEqual(env.submit('agent-d11',1,'@pass'),'duplicate-submission')
        with self.assertRaises(ValueError):
            env.settle()
        self.assertEqual(env.global_state(),initial)
        self.assertNotIn('budget.requested',env.observe('agent-d21')['state'])
        for a in env.active:
            if a!='agent-d11':
                env.submit(a,1,'@pass')
        env.settle()
        self.assertEqual(env.submit('agent-d11',1,'request'),'already-locked')
        self.assertEqual(env.pools,{'shared':70})
        self.assertEqual(env.cash['provider'],3)
        self.assertEqual(env.observe('agent-d21')['state']['budget.requested'],30)
        self.lock()
        env.settle()
        self.assertEqual(env.pools['shared'],50)
        self.assertEqual(env.reason,'task-condition')
        self.assertNotIn('project.registration1',env.knowledge['agent-d21'])
        self.assertNotIn('budget.approved',env.knowledge['agent-d12'])

    def test_illegal_and_permission(self):
        env=self.env
        self.assertEqual(env.submit('agent-d12',1,'request'),'invalid-action')
        self.assertEqual(env.submit('agent-d21',1,'respond'),'unavailable-action')
        env.roles['agent-d11']['grants']=[]
        self.assertEqual(env.submit('agent-d11',1,'request'),'permission-denied')
        self.assertEqual(env.pools['shared'],100)
        self.assertEqual(env.submit('agent-d11',1,'@exit'),'locked')

    def test_shortfall_and_cash(self):
        for key in ('resource','cash'):
            setup=deepcopy(self.profile['setup'])
            if key=='resource':
                setup['reserved']={'shared':80}
            else:
                setup['balances']['agent-d11']=1
            env=Environment(self.task,setup,'manual',1)
            before=env.global_state()
            self.lock(env)
            env.settle()
            self.assertEqual(env.global_state(),before)
            reason=env.observe('agent-d11')['previousOutcome']['result']
            self.assertTrue(reason.startswith('insufficient-'))

    def test_contention(self):
        # Both valid round-two requests fit individually, but not together.
        env=self.env
        self.lock()
        env.settle()
        env.claims['agent-d12.register']={'shared':60}
        self.lock()
        env.settle()
        self.assertEqual(env.pools['shared'],70)
        self.assertNotIn('respond',env.done)
        self.assertNotIn('agent-d12.register',env.done)
        self.assertIn('agent-d22.register',env.done)

    def test_messages_exit_accounting_replay(self):
        record=run(self.task,self.profile['setup'],FixedPolicy(self.profile['policy']),31)
        turns=replay(record,'agent-d21')
        self.assertFalse(turns[0]['observation']['messages'])
        self.assertEqual(turns[1]['observation']['state']['budget.requested'],30)
        self.assertEqual(turns[1]['observation']['messages'][0]['claim'],90)
        self.assertEqual(turns[1]['choice']['beliefs']['budget.requested']['estimate'],90)
        self.assertFalse(replay(record,'agent-d22')[1]['observation']['messages'])
        end=record['final']
        self.assertEqual(end['exited'],['agent-d22'])
        self.assertEqual(end['balances'],dict(self.profile['setup']['balances'],**{
            'agent-d11':25,'agent-d12':17,'agent-d21':24,'provider':9,'funder':35}))
        self.assertEqual(sum(end['balances'].values()),sum(record['initial']['balances'].values()))
        self.assertEqual(record['rounds'][-1]['settlement']['agent-d21']['goals'][0]['status'],'unknown')
        self.assertEqual(record,run(self.task,self.profile['setup'],FixedPolicy(self.profile['policy']),31))

    def test_enterprise_chance_and_disclosure(self):
        task,profile=example('enterprise')
        def execute(seed):
            return run(task,profile['setup'],FixedPolicy(profile['policy']),seed)
        hit=execute(31)
        self.assertEqual(hit,execute(31))
        self.assertEqual(hit['final']['state']['capacity.offered'],25)
        self.assertEqual(execute(2)['final']['state']['capacity.offered'],30)
        self.assertEqual(replay(hit,'agent-d21')[1]['observation']['state']['capacity.offered'],25)
        self.assertEqual(replay(hit,'agent-d12')[1]['observation']['state']['capacity.offered'],30)

    def test_all_exit_and_assumptions(self):
        for actor in self.env.active:
            self.env.submit(actor,1,'@exit')
        self.env.settle()
        self.assertEqual(self.env.reason,'all-exited')
        self.profile['setup']['parameters']['unitCost']=6
        with self.assertRaises(ValueError):
            Environment(self.task,self.profile['setup'],'manual',1)

    def test_partial_failure_and_retry(self):
        task,profile=example('enterprise')
        env=Environment(task,profile['setup'],'manual',31)
        event=env.task['events'][0]
        event['effects'][0]['op']='unsupported'
        self.lock(env)
        opening=env.global_state()
        with self.assertRaises(ValueError):
            env.settle()
        self.assertEqual(env.global_state(),opening)
        self.assertFalse(env.fired)
        event['effects'][0]['op']='add'
        env.settle()
        self.assertEqual(env.pools,{'lineHours':70})
        self.assertEqual(env.cash['provider'],3)

    def test_submission_order_does_not_choose_winner(self):
        def execute(reverse):
            env=Environment(self.task,self.profile['setup'],'manual',31)
            while not env.reason:
                for aid in sorted(env.active,reverse=reverse):
                    choices=env.observe(aid)['actions']
                    env.submit(aid,env.round,choices[0] if choices else '@pass')
                env.settle()
            return env.record['final'],env.record['rounds'][-1]['settlement']
        self.assertEqual(execute(False),execute(True))
