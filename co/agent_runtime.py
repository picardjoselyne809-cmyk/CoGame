"""Controlled autonomous research runtime for one role at a time."""
from typing import Any

from co.evidence import draft, require
from co.memory import AgentMemory
from co.tasks import proposal
from co.scenarios import research_plan


class AgentRuntime:
    def __init__(self, store, roles, models):
        self.store = store
        self.roles = roles
        self.models = models
        self.memory = AgentMemory(store)

    def research(self, viewer: str, task_id: str, run_id: str, when: str,
                 topics: list[str], description: str = '', scenario=None) -> dict[str, Any]:
        require(viewer in self.roles, '角色不存在')
        role = self.roles[viewer]
        plan = research_plan(scenario, viewer)
        if plan:
            topics = list(dict.fromkeys([*plan['topics'], *topics]))
            description += '\n情景研究重点：' + '；'.join(plan['terms'] + plan['deliverables'])
        retrieval = self.models.call('internal', 'retrieve', viewer, text=description,
                                     topics=topics, cutoff_time=when)
        ordered = retrieval.get('data', {}).get('order')
        if isinstance(ordered, list) and all(type(i) is int and 0 <= i < len(topics) for i in ordered):
            topics = list(dict.fromkeys([*(topics[i] for i in ordered), *topics]))
        cards, statuses = self.store.collect(viewer, role['entity']['id'], when, topics,
                                            **({'research': plan} if plan else {}))
        cards.sort(key=lambda card: topics.index(card['topic']))
        result = draft(role, cards, topics, description)
        extraction = self.models.extract(viewer, cards, cutoff_time=when)
        result['retrieval'] = retrieval['status']
        result['search'] = statuses
        if plan:
            result['scenarioResearch'] = plan
        result['extraction'] = extraction
        candidate = proposal(role, description, {}, cards)
        model_proposal = self.models.call('internal', 'propose', viewer, text=description,
                                          cards=cards, options=[x.get('value', {}).get('label', '') for x in candidate['proposal']['actions']
                                                               if isinstance(x.get('value'), dict)], cutoff_time=when)
        candidate['modelProposal'] = model_proposal
        source_ids = [card['id'] for card in cards]
        self.memory.remember(viewer, task_id, run_id, 'research',
                             dict(goals=result.get('fields', []), gaps=result.get('gaps', []),
                                  proposal=candidate, search=statuses, scenarioResearch=plan), source_ids)
        result['memory'] = self.memory.read(viewer, task_id, run_id)
        result['proposal'] = candidate
        return result

    def read_memory(self, viewer: str, task_id: str, run_id: str) -> list[dict[str, Any]]:
        require(viewer in self.roles, '角色不存在')
        return self.memory.read(viewer, task_id, run_id)
