"""Mechanical provenance checks, not an assertion that model interpretations are true."""
from datetime import date
import hashlib
import json
import re

DIMENSIONS=('authority','information','objectives','costs','physical-transition','counterfactual')


def validate_claims(raw, documents, actor, cutoff):
    claims, errors = [], []
    by_id={d['id']:d for d in documents}
    if not isinstance(raw,list):
        return [], ['模型claims不是数组']
    def verify(condition):
        if not condition:raise ValueError('引用未通过检查')
    for item in raw[:120]:
        try:
            verify(isinstance(item,dict) and item.get('actor') == actor)
            verify(item.get('dimension') in DIMENSIONS)
            verify(item.get('kind') in ('fact','normative','estimate'))
            verify(item.get('purpose') in ('decision','calibration'))
            doc=by_id[item['sourceId']]
            quote=item['quote']
            verify(isinstance(quote,str) and 8 <= len(quote) <= 3000)
            verify(any(s['locator']==item['locator'] and quote in s['text'] for s in doc['segments']))
            if item['purpose']=='decision':
                verify(doc.get('published') and date.fromisoformat(doc['published']) <= date.fromisoformat(cutoff))
                verify(not doc.get('historicalOutcome'))
            claim={k:item.get(k) for k in ('actor','dimension','sourceId','locator','quote','statement','kind',
                                          'purpose','factKey','value','unit','period','jurisdiction','caseId')}
            verify(isinstance(claim['statement'],str) and claim['statement'].strip())
            verify(isinstance(claim['factKey'],str) and claim['factKey'].strip())
            claim.update(sourceUrl=doc['url'],sourceDigest=doc['digest'],
                         verification='excerpt-matched; interpretation-needs-review')
            claim['id']=hashlib.sha256(json.dumps(claim,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            claims.append(claim)
        except (AssertionError,KeyError,TypeError,ValueError):
            errors.append('拒绝无效引用、越界角色或不满足决策时点的陈述')
    return list({c['id']:c for c in claims}.values()), errors


def assess_claims(claims, actors):
    groups={}
    for c in claims:
        key=tuple(str(c.get(k,'')) for k in ('actor','factKey','jurisdiction','period','unit'))
        groups.setdefault(key,[]).append(c)
    conflicts=[]
    for group in groups.values():
        # A model assertion with no stated value is not a numeric disagreement.
        vals={json.dumps(c['value'],sort_keys=True,ensure_ascii=False) for c in group if c.get('value') is not None}
        if len(vals)>1:
            conflicts.append(dict(factKey=group[0]['factKey'],basis=[c['id'] for c in group],status='unresolved'))
    gaps=[dict(actor=a,dimension=d,reason='缺少可追溯依据') for a in actors for d in DIMENSIONS
          if not any(c['actor']==a and c['dimension']==d for c in claims)]
    return dict(gaps=gaps,conflicts=conflicts,
                meaning='覆盖率只表示引用存在，不证明语义、授权或数字适用性已被独立核实。')


def number_supported(value, basis, claims):
    """Exact literal presence is necessary, never sufficient, for an observed scalar."""
    expected=str(value)
    tokens=[]
    for key in basis:
        tokens.extend(re.findall(r'(?<![0-9A-Za-z_.])-?\d+(?:\.\d+)?(?![0-9A-Za-z_.])',claims[key]['quote']))
    try:
        from fractions import Fraction
        return any(Fraction(t)==Fraction(expected) for t in tokens)
    except (ValueError,ZeroDivisionError):
        return False
