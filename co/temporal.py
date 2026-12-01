"""Temporal safety rules for agent research and historical simulations."""
from datetime import date
from typing import Any



def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


_COMPLETED = {
    'completed', 'complete', 'ended', 'end', 'finished', 'final', 'result',
    '已完成', '已结束', '已结算', '结果公布', '最终结果', '已公布',
}


def _day(value: Any) -> date | None:
    if value is None or value == '':
        return None
    require(isinstance(value, str), '时间字段必须是 YYYY-MM-DD')
    return date.fromisoformat(value[:10])


def decision(source: dict[str, Any], cutoff: str) -> dict[str, Any]:
    """Return whether a source may influence a simulation at ``cutoff``.

    ``end`` is deliberately not used: it is an applicability interval in the
    existing evidence schema, not proof that an event has ended.
    """
    limit = _day(cutoff)
    require(limit is not None, '缺少时间边界')
    result_at = _day(source.get('result_at') or source.get('resultAt'))
    event_end = _day(source.get('event_end_at') or source.get('eventEndAt'))
    status = str(source.get('status') or '').strip().lower()
    result = source.get('result')
    if result_at and result_at <= limit:
        return dict(status='ignored', reason='ignored_temporal_result', result_at=result_at.isoformat())
    if event_end and event_end <= limit:
        return dict(status='ignored', reason='ignored_temporal_end', event_end_at=event_end.isoformat())
    if result not in (None, '', [], {}):
        return dict(status='ignored', reason='ignored_temporal_result')
    if status in _COMPLETED or any(term in status for term in ('completed', 'finished', 'final', '已完成', '已结束', '已结算')):
        return dict(status='ignored', reason='ignored_temporal_status')
    if source.get('event_end_at') or source.get('result_at') or source.get('status'):
        return dict(status='accepted' if status not in ('unknown', '不确定') else 'uncertain',
                    reason=None if status not in ('unknown', '不确定') else 'temporal_uncertain')
    return dict(status='accepted', reason=None)
