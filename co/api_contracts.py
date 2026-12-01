"""Validation for requests crossing the HTTP/API boundary."""
from typing import Any

from co.evidence import require


def model_selection(payload: Any) -> tuple[str | None, str | None]:
    require(isinstance(payload, dict), '请求体必须是 JSON 对象')
    service = payload.get('service')
    model = payload.get('model')
    require(service is None or isinstance(service, str) and bool(service.strip()), '服务名无效')
    require(service is None or isinstance(model, str) and bool(model.strip()), '模型名无效')
    return service, model if service is not None else None
