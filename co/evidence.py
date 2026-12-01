import base64
import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode, urlsplit
from co.inputs import parse
from co.temporal import decision
from co.search_provider import CatalogSearchProvider, SearchProvider

TOPICS = ['组织架构', '历史和重大事件', '政策制度', '绩效', '财务', '发展情况']
KINDS = ['直接事实', '推算区间', '用户假设', '未知值']


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def day(value):
    require(date.fromisoformat(value).isoformat() == value, '请使用 YYYY-MM-DD')
    return value


def eligible(source, viewer, entity, when):
    access = source['access']
    return (source['entity'] == entity and (access == '*' or isinstance(access,list) and viewer in access)
            and source['published'] <= when and (not source.get('start') or source['start'] <= when)
            and (not source.get('end') or when <= source['end']))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError('来源重定向未授权')


def fetch(url):
    require(urlsplit(url).scheme in ('http','https'), '仅允许 HTTP(S)')
    with build_opener(NoRedirect()).open(Request(url), timeout=6) as response:
        data = response.read(4_000_001)
    require(len(data) <= 4_000_000, '来源超过 4 MB')
    return data


class Evidence:
    def __init__(self, db, catalog, root,boundary=None,provider: SearchProvider|None=None):
        self.db, self.catalog, self.root = db, catalog, Path(root)
        self.boundary=boundary
        self.provider = provider or CatalogSearchProvider()
        with self.connection() as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS cards (id TEXT PRIMARY KEY, body TEXT)')

    @contextmanager
    def connection(self):
        if self.boundary:
            with self.boundary.vault.connection() as conn:
                yield conn
            return
        with closing(sqlite3.connect(self.db)) as conn, conn:
            yield conn

    def extract(self, meta, data, ext):
        if self.boundary:
            require(isinstance(meta.get('provider'),str) and meta['provider'].strip(),'缺少资料提供方')
            require(not meta.get('sourceVersion') or isinstance(meta['sourceVersion'],str),'来源版本必须为文本标识')
        day(meta['published'])
        for k in ('start','end'):
            if meta.get(k):
                day(meta[k])
        require(not (meta.get('start') and meta.get('end') and meta['start'] > meta['end']), '适用期颠倒')
        require(meta['topic'] in TOPICS and meta['kind'] in KINDS, '分类无效')
        require(meta['source'].strip() and meta['field'].strip(), '缺少来源或支持字段')
        rows, errors = parse(ext, data, meta['entity'])
        cards = []
        for row in rows:
            c = {k:meta.get(k) for k in ('entity','source','url','path','published','start','end','access','topic','kind','field',
                                          'event_at','event_end_at','result_at','status')}
            c.update(row)
            c['digest'] = hashlib.sha256(data).hexdigest()
            c.update(provider=meta.get('provider'),sourceVersion=meta.get('sourceVersion') or c['digest'],
                     grant=dict(entity=c['entity'],readers=c['access'],start=c['start'],end=c['end'],topic=c['topic']))
            c['id'] = hashlib.sha256(json.dumps(c, sort_keys=True).encode()).hexdigest()
            cards.append(c)
        return cards, errors

    def save(self, cards):
        with self.connection() as conn:
            conn.executemany('INSERT OR IGNORE INTO cards VALUES (?,?)', [(c['id'],json.dumps(c)) for c in cards])
            if self.boundary:
                for card in cards:
                    self.boundary.audit('source-grant',{k:card[k] for k in ('id','provider','sourceVersion','grant')})

    def fetch(self,url):
        if self.boundary:
            require(self.boundary.cfg['externalSearch'],'外部检索已禁用')
            require(urlsplit(url).scheme=='https','部署模式的检索需要 HTTPS')
        return fetch(url)

    def eligible(self, source, viewer, entity, when):
        return eligible(source, viewer, entity, when)

    def status(self, source, code, result, count=None, error=None, provider_name=None):
        value = dict(source=source.get('source', source.get('url', source.get('path', '未命名'))),
                     provider=provider_name or self.provider.name, code=code, result=result)
        if count is not None:
            value['count'] = count
        if error:
            value['error'] = error
        return value

    def query_index(self, source, viewer, entity, when):
        endpoint = source['index']
        query = urlencode(dict(entity=entity, topic=source['topic'], asOf=when))
        entries = json.loads(self.fetch(endpoint + ('&' if '?' in endpoint else '?') + query))
        require(isinstance(entries,list) and len(entries)<=50, '索引返回格式无效')
        found = []
        for entry in entries:
            if not eligible(entry,viewer,entity,when) or entry['topic'] != source['topic']:
                continue
            if decision(entry, when)['status'] != 'accepted':
                continue
            # Index credentials never authorize a fetch on another origin.
            dest = urlsplit(entry['url'])
            origin = urlsplit(endpoint)
            require((dest.scheme,dest.netloc)==(origin.scheme,origin.netloc),'索引返回未授权来源')
            if source['access'] != '*':
                entry['access'] = [a for a in source['access'] if entry['access']=='*' or a in entry['access']]
            rows, errors = self.extract(entry,self.fetch(entry['url']),entry['format'])
            require(not errors,'索引资料格式无效')
            found.extend(rows)
        return found

    def collect(self, viewer, entity, when, topics, *, research=None):
        day(when)
        require(topics and all(t in TOPICS for t in topics), '请选择有效检索主题')
        with self.connection() as conn:
            local = [json.loads(r[0]) for r in conn.execute('SELECT body FROM cards')]
        cards = [c for c in local if eligible(c, viewer, entity, when) and c['topic'] in topics]
        if research and hasattr(self.provider, 'collect_research'):
            batch = self.provider.collect_research(self, viewer, entity, when, topics, research)
        else:
            batch = self.provider.collect(self, viewer, entity, when, topics)
        cards.extend(batch.cards)
        statuses = batch.statuses
        result=list({c['id']:c for c in cards}.values())
        if research:
            def relevance(card):
                text = ' '.join(str(card.get(k, '')) for k in ('field','quote','source','value'))
                return -sum(term in text for term in research['terms'])
            result.sort(key=relevance)
        if self.boundary:
            self.boundary.audit('role-evidence',dict(viewer=viewer,entity=entity,when=when,
                records=[{k:c.get(k) for k in ('id','provider','sourceVersion','grant')} for c in result]))
        return result,statuses

    def preview(self, viewer, entity, when, payload):
        meta = dict(payload, entity=entity, provider=viewer,access='*' if payload.get('public') is True else [viewer])
        if payload.get('url'):
            match = next((s for s in self.catalog if s.get('url') == payload['url']
                          and eligible(s, viewer, entity, when)
                          and decision(s, when)['status'] == 'accepted'), None)
            require(match, 'URL 不在当前授权及时点范围内')
            # Managed sources are refreshed at confirmation, never copied into a weaker ACL.
            return self.extract(match, self.fetch(match['url']), match['format'])
        require(meta['published'] and day(meta['published']) <= day(when), '缺少发布日期或晚于模拟时点')
        data = base64.b64decode(payload['data'], validate=True)
        require(len(data) <= 4_000_000, '文件超过 4 MB')
        meta['source'] = payload['filename']
        return self.extract(meta, data, Path(meta['source']).suffix.lower()[1:])


def draft(role, cards, topics, description):
    fields = {}
    for c in cards:
        key = (c['field'], c.get('period',''), c.get('unit',''))
        fields.setdefault(key, []).append(c)
    summaries = []
    for (field,period,unit), group in fields.items():
        values = {json.dumps(c['value']) for c in group if c['kind']=='直接事实'}
        summaries.append(dict(field=field, period=period, unit=unit, status='来源冲突，待核实' if len(values)>1 else '已收录',
                              evidence=[c['id'] for c in group]))
    missing = [t for t in topics if not any(c['topic']==t for c in cards)]
    cost = []
    for c in cards:
        if c['field']=='年度总支出' and not any(v['field']=='业务量' and v.get('period')==c.get('period')
                                               and v['kind']=='直接事实' for v in cards):
            cost.append(dict(field='单位成本',kind='未知值',period=c.get('period'),missing=['同主体、同期间和同核算范围的业务量'],basis=c['id']))
    return dict(role=role, description=dict(kind='用户假设',value=description), fields=summaries,
                unknownTopics=missing, gaps=cost, evidence=cards)
