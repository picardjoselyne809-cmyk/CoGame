"""Local runner. Strategies receive actor observations only."""
import argparse
import json
from pathlib import Path
from co.services.simulation_service import SimulationService

ROOT=Path(__file__).resolve().parent.parent


class FixedPolicy:
    version='fixed-regression-v1'

    def __init__(self, instructions):
        self.instructions=instructions

    def choose(self, observation):
        aid=observation['actor']
        rule=self.instructions.get(aid,{}).get(str(observation['round']),{})
        # This test policy takes received statements at face value.
        beliefs={m['field']:{'estimate':m['claim'],'source':m['sender']} for m in observation['messages']}
        default=next(iter(observation['actions']),'@pass')
        return rule.get('action',default),beliefs,rule.get('messages',[])


def advance(env,policy):
    for actor in env.active:
        action,beliefs,messages=policy.choose(env.observe(actor))
        for i,msg in enumerate(messages):
            from uuid import uuid5,NAMESPACE_URL
            mid=uuid5(NAMESPACE_URL,f'{env.run_id}/{actor}/{env.round}/{i}').hex
            env.send(actor,msg['to'],msg['field'],msg['claim'],message_id=mid)
        result=env.submit(actor,env.round,action,beliefs)
        if result not in ('locked','already-locked'):
            raise ValueError(f'策略提交失败 {actor} {action} {result}')
    env.settle()


def run(task,setup,policy,seed):
    env=SimulationService().create_environment(task,setup,policy.version,seed)
    while not env.reason:
        advance(env,policy)
    return env.record


def load(path):
    return json.loads(Path(path).read_text('utf-8'))


def main():
    parser=argparse.ArgumentParser(description='CoGame 可回放实验')
    commands=parser.add_subparsers(dest='command',required=True)
    r=commands.add_parser('run')
    r.add_argument('--task',default=ROOT/'examples/frozen-public.json')
    r.add_argument('--experiment',default=ROOT/'examples/run-public.json')
    r.add_argument('--seed',type=int,default=31)
    r.add_argument('--out',required=True)
    p=commands.add_parser('replay')
    p.add_argument('record')
    p.add_argument('--actor',required=True)
    p.add_argument('--out')
    args=parser.parse_args()
    if args.command=='run':
        profile=load(args.experiment)
        result=run(load(args.task),profile['setup'],FixedPolicy(profile['policy']),args.seed)
        # Keep the exact policy configuration in the trusted audit record.
        result['policyInputs']=profile['policy']
    else:
        result=SimulationService().replay(load(args.record),args.actor)
    body=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
    if args.out:
        Path(args.out).write_text(body+'\n','utf-8')
    else:
        print(body)


if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,OSError) as error:
        raise SystemExit('实验未完成：'+str(error)) from None
