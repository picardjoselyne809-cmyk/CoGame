"""Versioned domain profiles; never infer authority or utilities from a case name."""
from copy import deepcopy
import json
from pathlib import Path


def catalog():
    return json.loads((Path(__file__).parent / 'scenario_profiles.json').read_text('utf8'))


def profile(scenario):
    if scenario is None:
        return None
    if not isinstance(scenario, dict) or scenario.get('id') not in catalog():
        raise ValueError('未知情景，请选择已注册情景')
    p = catalog()[scenario['id']]
    if scenario.get('version', p['version']) != p['version']:
        raise ValueError('情景版本不匹配')
    return deepcopy(p)


def research_plan(scenario, actor):
    p = profile(scenario)
    if p is None:
        return None
    bindings = scenario.get('roleBindings', {})
    if not isinstance(bindings, dict) or actor not in bindings:
        raise ValueError('情景研究需要显式绑定当前智能体的研究职责')
    focus = bindings[actor]
    if focus not in p['researchRoles']:
        raise ValueError('未知情景研究职责')
    return dict(scenario=p['id'], version=p['version'], focus=focus,
                **deepcopy(p['researchRoles'][focus]), checks=p['checks'],
                meaning='研究职责不等于已经核实的行政授权或独立博弈玩家。')


def assessment(task):
    scenario = task.get('scenario', task.get('assumptions', {}).get('scenario'))
    p = profile(scenario)
    if p is None:
        return None
    mode = scenario.get('evidenceMode')
    evidence = scenario.get('evidence', [])
    if not isinstance(evidence, list) or any(not isinstance(e, dict) for e in evidence):
        raise ValueError('情景依据需要证据数组')
    missing = []
    if mode not in ('synthetic', 'calibrated'):
        missing.append('声明合成实验或历史校准实验')
    if scenario.get('modelScope') not in ('finite-abstraction', 'dynamic-physical'):
        missing.append('声明有限抽象或动态物理模型范围')
    if scenario.get('modelScope') == 'dynamic-physical':
        missing.append('当前求解器尚未支持动态物理状态与多阶段信息集，不能降格为静态表求解')
    if mode == 'calibrated':
        for dimension in p['requiredEvidence']:
            if not any(e.get('dimension') == dimension and e.get('sourceId') and e.get('locator')
                       and e.get('caseId') and e.get('purpose') == 'calibration' for e in evidence):
                missing.append('缺少可追溯校准依据：' + dimension)
        calibration = {e['caseId'] for e in evidence if e.get('purpose') == 'calibration' and e.get('caseId')}
        validation = {e['caseId'] for e in evidence if e.get('purpose') == 'validation'
                      and e.get('caseId') and e.get('sourceId') and e.get('locator')}
        if not validation - calibration:
            missing.append('需要独立于校准案例的验证案例')
    return dict(id=p['id'], version=p['version'], evidenceMode=mode, missing=missing,
                meaning='合成收益下的均衡不代表真实治理最优解；历史行动不自动生成收益或策略。',
                requiredComparisons=p['comparisons'], checks=p['checks'])
