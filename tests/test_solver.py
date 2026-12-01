import json
import tempfile
import unittest
from copy import deepcopy
from itertools import product
from pathlib import Path
from co.solve import analyze
from co.simulate import ROOT,load
from test_tasks import setup_task


def case(kind):
    return load(ROOT/'examples'/('benchmark-'+kind+'.json'))


class BenchmarkTests(unittest.TestCase):
    def test_prisoners_dilemma(self):
        r=analyze(case('static'))
        self.assertEqual(r['status'],'solved')
        self.assertEqual(r['checked'],4)
        self.assertEqual(r['solutions'],[dict(actions={'A':'D','B':'D'},payoffs=['1','1'],
                                             maxDeviationGain={'A':'0','B':'0'},
                                             deviationGains={p:{'C':'-1','D':'0'} for p in ['A','B']})])
        # Switching D to C against D pays zero instead of one.

    def test_no_pure_and_ties(self):
        t=case('static')
        for row in t['game']['payoffs']:
            u=1 if row['actions'][0]==row['actions'][1] else -1
            row['payoffs']=[u,-u]
        r=analyze(t)
        self.assertEqual((r['status'],r['checked'],r['solutions']),('no-pure-equilibrium',4,[]))
        for row in t['game']['payoffs']:
            row['payoffs']=[0,0]
        self.assertEqual(len(analyze(t)['solutions']),4)

    def test_bayesian(self):
        r=analyze(case('bayes'))
        self.assertEqual(r['checked'],8)
        self.assertEqual(len(r['solutions']),1)
        s=r['solutions'][0]
        self.assertEqual(s['plans'],{'A':{'L':'L','H':'H'},'B':{'only':'H'}})
        self.assertEqual(s['expectedPayoffs'],['2','2/3'])
        self.assertEqual(s['maxInterimDeviationGain'],{'A':{'L':'0','H':'0'},'B':{'only':'0'}})

    def test_prior_and_information(self):
        t=case('bayes')
        t['game']['commonPrior']=False
        self.assertEqual(analyze(t)['status'],'unsupported')
        t['game']['commonPrior']=True
        t['game']['prior'][0]['probability']='1/4'
        self.assertEqual(analyze(t)['status'],'needs-input')
        t['game']['order']='sequential'
        self.assertEqual(analyze(t)['status'],'unsupported')

    def test_correlated_types_condition_on_own_signal(self):
        t=case('bayes')
        game=t['game']
        game['types']['B']=['x','y']
        game['prior']=[dict(types=['L','x'],probability='1/3'),dict(types=['H','y'],probability='2/3')]
        game['payoffs']=[dict(row,types=[row['types'][0],v]) for row in game['payoffs'] for v in ['x','y']]
        r=analyze(t)
        self.assertEqual(r['checked'],16)
        self.assertEqual(len(r['solutions']),1)
        self.assertEqual(r['solutions'][0]['plans']['B'],{'x':'L','y':'H'})
        self.assertEqual(r['solutions'][0]['expectedPayoffs'],['2','1'])

    def test_private_signals_with_common_payoffs(self):
        t=case('bayes')
        t['game']['payoffKnowledge']='common'
        self.assertEqual(analyze(t)['status'],'needs-input')
        for row in t['game']['payoffs']:
            row['payoffs']=[int(a=='H') for a in row['actions']]
        r=analyze(t)
        self.assertEqual(r['method'],'pure-bayes-nash')
        self.assertEqual(r['solutions'][0]['plans'],{'A':{'L':'H','H':'H'},'B':{'only':'H'}})

    def test_tree_including_off_path(self):
        t=case('tree')
        r=analyze(t)
        s=r['solution']
        self.assertEqual(s['path'],['in','accept'])
        self.assertEqual(s['payoffs'],['2','2'])
        self.assertEqual([p['maxDeviationGain'] for p in s['policy']],['0','0'])
        t['game']['tree']['moves'][0]['next']['payoffs']=[3,1]
        s=analyze(t)['solution']
        self.assertEqual(s['path'],['out'])
        self.assertEqual(s['policy'][0]['action'],'accept')  # off the equilibrium path
        t['game']['tree']['moves'][0]['next']['payoffs']=[2,1]
        self.assertEqual(analyze(t)['solution']['path'],['out'])  # first tied branch
        t['game']['history']='restricted'
        self.assertEqual(analyze(t)['status'],'unsupported')

    def test_limits_and_invalid_data(self):
        t=case('static')
        t['game']['payoffs'].pop()
        self.assertEqual(analyze(t)['status'],'needs-input')
        t['game']['coalitional']=True
        self.assertEqual(analyze(t)['status'],'unsupported')
        t['game']['coalitional']=False
        t['actions']['A']=[str(i) for i in range(9)]
        self.assertEqual(analyze(t)['status'],'size-limit')

    def test_frozen_four_actor_routing(self):
        real=load(ROOT/'examples/frozen-public.json')
        r=analyze(real)
        self.assertEqual((r['status'],r['structure']['order'],r['structure']['playerCount']),
                         ('unsupported','hybrid',4))
        self.assertIsNone(r['structure']['payoffKnowledge'])
        with tempfile.TemporaryDirectory() as folder:
            svc,spec=setup_task(folder,'public')
            assumptions=spec['assumptions']
            actors=list(svc.roles)
            ids=[]
            for aid in actors:
                p=assumptions['proposals'][aid]
                a=p['actions'][0]
                a.update(after=[],observers=actors[:])
                p.update(partners=[],information=[],constraints=[],resources=[],costs=[])
                ids.append(a['id'])
            # No horizon claim: the DAG alone cannot prove a one-shot game.
            g=assumptions['game']=dict(typeKnowledge='public',payoffKnowledge='common',agreements='none',coalitional=False)
            def freeze():
                d=svc.handle('create',spec,actors[0])
                f=svc.handle('freeze',dict(task=d['task'],revision=1,confirmed=True),actors[0])
                return analyze(svc.engine_input(f['version']))
            self.assertEqual(freeze()['status'],'needs-input')
            g['rounds']=1
            g['payoffs']=[dict(actions=list(a),payoffs=[int(x==k) for x,k in zip(a,ids)])
                          for a in product(*[[k,'@pass','@exit'] for k in ids])]
            static=freeze()
            self.assertEqual((static['method'],static['checked']),('pure-nash',81))
            self.assertEqual(len(static['solutions'][0]['actions']),4)
            # Change only action disclosure: one-shot Nash does not depend on seeing a peer choose.
            first=assumptions['proposals'][actors[0]]['actions'][0]
            first['observers']=[actors[0]]
            hidden=freeze()
            self.assertEqual(hidden['solutions'],static['solutions'])
            self.assertEqual(hidden['structure']['actionDisclosure'],'restricted')
            first['observers']=actors[:]
            # A chain implies multiple decision epochs; providing rounds=1 would contradict it.
            for i in range(1,len(ids)):
                assumptions['proposals'][actors[i]]['actions'][0]['after']=[ids[i-1]]
            schedule_only=freeze()
            self.assertEqual(schedule_only['status'],'needs-input')
            self.assertEqual(schedule_only['structure']['playerCount'],4)
            del g['rounds']
            sequential=freeze()
            self.assertEqual((sequential['method'],sequential['status']),('backward-induction','needs-input'))
            self.assertEqual(sequential['structure']['playerCount'],4)
            # Only first-action visibility changes; utilities and their common knowledge stay unchanged.
            first['observers']=[actors[0]]
            restricted=freeze()
            self.assertEqual((restricted['status'],restricted['structure']['historyVisibility']),('unsupported','restricted'))
            self.assertEqual(restricted['structure']['payoffKnowledge'],'common')
            self.assertEqual(restricted['structure']['players'],actors)
