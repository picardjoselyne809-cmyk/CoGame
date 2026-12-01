import unittest
from fractions import Fraction as F
from itertools import product
from co.mechanism import Mechanism,compare,SELECTIONS
from co.benchmarks import Issue
from co.simulate import ROOT, load


def case(name='cooperation'):
    return load(ROOT/'examples'/('mechanism-'+name+'.json'))


class MechanismTests(unittest.TestCase):
    def test_screen_preserves_both_selection_rules(self):
        m=Mechanism(case())
        full=m.search('grid')
        screened=m.search('screen')
        self.assertEqual((full['innerSolves'],screened['innerSolves']),(11,3))
        self.assertEqual(m.windows,[(F(27,8),F(32,5))])
        for x,y in zip(full['candidates'],screened['candidates']):
            self.assertEqual(x['x'],y['x'])
            for s in SELECTIONS:
                self.assertEqual(x['selected'][s]['feasible'],y['selected'].get(s,{}).get('feasible',False))
                if not y['pruned']:
                    self.assertEqual(x,y)
        for x in (F(27,8),F(32,5)):
            row=m.evaluate(x,True)
            eq=row['selected']['highest-objective']
            self.assertTrue(eq['feasible'])
            self.assertFalse(row['selected']['lowest-objective']['feasible'])
            self.assertFalse(any(eq['exitShortfalls'].values()))
            self.assertEqual(row['budgetExcess'],0)
        self.assertEqual(m.evaluate(F(641,100),True)['budgetExcess'],F(1,100))

    def test_reference_and_sensitivity(self):
        r=compare(case(),1)
        versions=r['versions']
        for version,param,gap in [('grid',4,F(5,8)),('screen',4,F(5,8)),('refine',F(17,5),F(1,40)),('reference',F(27,8),0)]:
            s=versions[version]['selections']
            best=s['highest-objective']['best']
            self.assertEqual((best['x'],s['highest-objective']['gapToReference']),(param,gap))
            self.assertEqual(best['payoffs'],{'provider':1+param,'partner':5})
            self.assertEqual(best['objective'],12-param)
            self.assertIsNone(s['lowest-objective']['best'])
        self.assertEqual(versions['reference']['selections']['highest-objective']['feasibleCount'],606)
        self.assertFalse(r['continuousInfeasibilityCertified'])

    def test_no_common_outcome(self):
        r=compare(case('unacceptable'),1)
        self.assertTrue(r['continuousInfeasibilityCertified'])
        self.assertEqual(r['versions']['screen']['innerSolves'],0)
        self.assertEqual(r['versions']['reference']['innerSolves'],2001)
        for v in r['versions'].values():
            for s in v['selections'].values():
                self.assertFalse(s['feasibleCount'])
                self.assertIsNone(s['gapToReference'])

    def test_heuristic_can_miss_an_interior_island(self):
        t=case()
        players=t['players']
        for p in players:
            t['actions'][p].append('alternative')
            t['mechanism']['outside'][p]['payoff']=0
        t['mechanism']['budget']=20
        rows=[]
        outcomes=[]
        for a,b in product(*t['actions'].values()):
            cooperative=a==b=='participate'
            u=[2,2] if cooperative else [0,0]
            w=[1,0] if cooperative else [0,0]
            if (a,b)==('alternative','participate'):
                u[0]='637/100'
            if (a,b)==('participate','alternative'):
                w[1]='9/20'
            rows.append(dict(actions=[a,b],payoffs=u))
            outcomes.append(dict(actions=[a,b],paymentWeights=w,cooperation=cooperative,
                                 plannerValue=12 if cooperative else 0))
        t['game']['payoffs']=rows
        t['mechanism']['outcomes']=outcomes
        m=Mechanism(t)
        self.assertEqual(m.windows,[(0,10)])
        self.assertIsNone(m.search('refine')['selections']['highest-objective']['best'])
        ref=m.search('reference')['selections']['highest-objective']['best']
        self.assertEqual(ref['x'],F(437,100))

    def test_invalid_exit_and_budget_definition(self):
        t=case()
        t['mechanism']['outside']['provider']['payoff']=10
        with self.assertRaises(Issue):
            Mechanism(t)
        t=case()
        t['mechanism']['budgetScope']='unknown'
        with self.assertRaises(Issue):
            Mechanism(t)

    def test_budget_covers_noncooperative_promises(self):
        t=case()
        t['mechanism']['outcomes'][1]['paymentWeights']=[2,0]
        m=Mechanism(t)
        self.assertEqual(m.evaluate(F(4),True)['budgetExcess'],F(8,5))
        self.assertFalse(m.evaluate(F(4),False)['selected']['highest-objective']['feasible'])

    def test_all_four_parties_preserved(self):
        t=case()
        rows=t['game']['payoffs']
        outcomes=t['mechanism']['outcomes']
        t['game']['payoffs']=[]
        t['mechanism']['outcomes']=[]
        for p in ['unit3','unit4']:
            t['players'].append(p)
            t['actions'][p]=['participate','exit']
            t['mechanism']['outside'][p]=dict(action='exit',payoff=2)
        for row,o in zip(rows,outcomes):
            for extra in product(['participate','exit'],repeat=2):
                actions=row['actions']+list(extra)
                t['game']['payoffs'].append(dict(actions=actions,payoffs=row['payoffs']+
                                                [3 if a=='participate' else 2 for a in extra]))
                t['mechanism']['outcomes'].append(dict(o,actions=actions,paymentWeights=o['paymentWeights']+[0,0],
                    cooperation=o['cooperation'] and 'exit' not in extra))
        best=Mechanism(t).search('screen')['selections']['highest-objective']['best']
        self.assertEqual(set(best['payoffs']),set(t['players']))
        self.assertEqual(best['x'],4)
