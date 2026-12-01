"""Stable search-provider contracts for role-scoped evidence retrieval.

Providers are deliberately small: they receive an Evidence store for the
existing authorization, parsing and temporal-safety rules, and return a
normalized batch. A future search engine or database adapter can implement
the same contract without changing AgentRuntime or the HTTP API.
"""
from dataclasses import dataclass
import json
import os
from typing import Any, Protocol
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@dataclass
class SearchBatch:
    cards: list[dict[str, Any]]
    statuses: list[dict[str, Any]]


class SearchProvider(Protocol):
    name: str

    def collect(self, store: Any, viewer: str, entity: str, when: str,
                topics: list[str]) -> SearchBatch:
        """Return only evidence allowed for this viewer and time boundary."""


class CatalogSearchProvider:
    """Provider for configured local files, URLs and authorized indexes."""

    name = 'catalog'

    def collect(self, store: Any, viewer: str, entity: str, when: str,
                topics: list[str]) -> SearchBatch:
        sources = [s for s in store.catalog
                   if store.eligible(s, viewer, entity, when)
                   and s['topic'] in topics]
        return collect_sources(store, self.name, viewer, entity, when, topics, sources)


def collect_sources(store: Any, provider_name: str, viewer: str, entity: str,
                    when: str, topics: list[str], sources: list[dict[str, Any]]) -> SearchBatch:
    """Apply the same authorization, temporal and extraction rules to any source list."""
    from co.temporal import decision

    cards: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    for source in sorted(sources, key=lambda item: topics.index(item['topic'])):
        temporal = decision(source, when)
        if temporal['status'] != 'accepted':
            statuses.append(store.status(source, 'temporal', temporal['reason'] or '时间不确定', provider_name=provider_name))
            continue
        if store.boundary and not store.boundary.cfg['externalSearch'] and ('url' in source or 'index' in source):
            statuses.append(store.status(source, 'disabled', '外部检索已禁用', provider_name=provider_name))
            continue
        try:
            if 'index' in source:
                found = store.query_index(source, viewer, entity, when)
                cards.extend(found)
                statuses.append(store.status(source, 'ok', '已查询', len(found), provider_name=provider_name))
                continue
            data = store.fetch(source['url']) if 'url' in source else (store.root / source['path']).read_bytes()
            found, errors = store.extract(source, data, source['format'])
            if not errors:
                cards.extend(found)
            statuses.append(store.status(source, 'ok' if not errors else 'invalid', errors or '已检索',
                                          len(found) if not errors else None, provider_name=provider_name))
        except Exception as exc:
            statuses.append(store.status(source, 'provider_error', '读取或提取失败',
                                          error=type(exc).__name__, provider_name=provider_name))
    return SearchBatch(cards, statuses)


class HttpJsonSearchProvider:
    """Adapter for an administrator-approved HTTPS endpoint returning catalog entries.

    The endpoint returns a JSON list of normal catalog source objects. It never
    receives role credentials; only the role's public entity, topic and cutoff
    are sent. The API key is read from the server environment.
    """

    def __init__(self, endpoint: str, api_key_env: str | None = None, name: str = 'external-json'):
        parts = urlsplit(endpoint)
        require(parts.scheme == 'https' and parts.netloc, '外部搜索端点必须使用 HTTPS')
        self.endpoint = endpoint
        self.api_key_env = api_key_env
        self.name = name

    def collect(self, store: Any, viewer: str, entity: str, when: str,
                topics: list[str]) -> SearchBatch:
        return self.collect_research(store, viewer, entity, when, topics, None)

    def collect_research(self, store, viewer, entity, when, topics, research):
        cards: list[dict[str, Any]] = []
        statuses: list[dict[str, Any]] = []
        for topic in topics:
            try:
                params = {'entity': entity, 'topic': topic, 'asOf': when}
                if research:
                    params.update(scenario=research['scenario'], focus=research['focus'],
                                  q=' '.join(research['terms']))
                query = urlencode(params)
                url = self.endpoint + ('&' if '?' in self.endpoint else '?') + query
                headers = {'Accept': 'application/json'}
                if self.api_key_env:
                    key = os.environ.get(self.api_key_env)
                    require(key, f'缺少外部搜索密钥环境变量 {self.api_key_env}')
                    headers['Authorization'] = 'Bearer ' + key
                with build_opener(_NoRedirect()).open(Request(url, headers=headers), timeout=6) as response:
                    body = response.read(4_000_001)
                require(len(body) <= 4_000_000, '外部搜索返回超过 4 MB')
                entries = json.loads(body)
                require(isinstance(entries, list) and len(entries) <= 50, '外部搜索返回格式无效')
                valid = []
                for entry in entries:
                    require(isinstance(entry, dict), '外部搜索条目无效')
                    require(entry.get('topic') == topic, '外部搜索条目主题不匹配')
                    if store.eligible(entry, viewer, entity, when):
                        if entry.get('url'):
                            source_origin = urlsplit(self.endpoint)
                            dest_origin = urlsplit(entry['url'])
                            require((source_origin.scheme, source_origin.netloc) ==
                                    (dest_origin.scheme, dest_origin.netloc), '外部搜索返回未授权来源')
                        valid.append(entry)
                batch = collect_sources(store, self.name, viewer, entity, when, topics, valid)
                cards.extend(batch.cards)
                statuses.extend(batch.statuses)
                if not valid:
                    statuses.append(dict(provider=self.name, topic=topic, code='ok', result='未找到授权资料', count=0))
            except Exception as exc:
                statuses.append(dict(provider=self.name, topic=topic, code='provider_error',
                                     result='外部搜索失败', error=type(exc).__name__))
        return SearchBatch(cards, statuses)


class CompositeSearchProvider:
    """Run multiple approved providers while preserving each status origin."""

    name = 'composite'

    def __init__(self, providers: list[SearchProvider]):
        require(providers, '至少需要一个搜索适配器')
        self.providers = providers

    def collect(self, store: Any, viewer: str, entity: str, when: str,
                topics: list[str]) -> SearchBatch:
        return self.collect_research(store, viewer, entity, when, topics, None)

    def collect_research(self, store, viewer, entity, when, topics, research):
        cards: list[dict[str, Any]] = []
        statuses: list[dict[str, Any]] = []
        for provider in self.providers:
            if research and hasattr(provider, 'collect_research'):
                batch = provider.collect_research(store, viewer, entity, when, topics, research)
            else:
                batch = provider.collect(store, viewer, entity, when, topics)
            cards.extend(batch.cards)
            statuses.extend(batch.statuses)
        return SearchBatch(cards, statuses)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError('外部搜索重定向未授权')
