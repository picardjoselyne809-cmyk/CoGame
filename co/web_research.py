"""Public search and bounded original-document retrieval, separate from role ACLs."""
from datetime import datetime, timezone
import hashlib
import http.client
import io
import ipaddress
import json
import os
import re
import socket
import ssl
from urllib.parse import urlencode, urlsplit, urlunsplit, parse_qsl
from urllib.parse import urljoin
import gzip
import zlib
import time
from co.evidence import require
from co.inputs import PageText

MAX_BYTES = 4_000_000


def public_target(url):
    p = urlsplit(url)
    require(p.scheme == 'https' and p.hostname and not p.username and not p.password
            and p.port in (None, 443), '公开来源必须为无凭证的 HTTPS 地址')
    addresses = list(dict.fromkeys(row[4][0] for row in socket.getaddrinfo(p.hostname, 443, type=socket.SOCK_STREAM)))
    require(addresses and all(ipaddress.ip_address(a).is_global for a in addresses), '公开检索禁止访问内网或保留地址')
    addresses.sort(key=lambda a:ipaddress.ip_address(a).version)
    return p, addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, timeout=20, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Try other public DNS answers within one total connection budget.
        addresses=[self.address];deadline=time.monotonic()+self.timeout;last=None
        for index in range(4):
            if index>=len(addresses):break
            remaining=deadline-time.monotonic()
            if remaining<=0:break
            sock=None
            try:
                sock=socket.create_connection((addresses[index],443),min(8,remaining))
                sock.settimeout(min(8,max(.1,deadline-time.monotonic())))
                self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
                self.sock.settimeout(self.timeout)
                return
            except (OSError,TimeoutError) as exc:
                if sock:sock.close()
                last=exc
                if index==0:
                    resolved=list(dict.fromkeys(r[4][0] for r in socket.getaddrinfo(self.host,443,type=socket.SOCK_STREAM)))
                    require(resolved and all(ipaddress.ip_address(a).is_global for a in resolved),'公开检索禁止访问内网或保留地址')
                    addresses.extend(a for a in sorted(resolved,key=lambda a:ipaddress.ip_address(a).version) if a not in addresses)
        if last:raise last
        raise TimeoutError('public connection budget exhausted')


def canonical_source_url(url):
    """Drop known transient government WAF tokens, preserving functional query fields."""
    p=urlsplit(url)
    if p.hostname and (p.hostname=='gov.cn' or p.hostname.endswith('.gov.cn')):
        query=urlencode([(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if k.upper() not in ('COLLCC','LMCL')])
        return urlunsplit((p.scheme,p.netloc,p.path,query,''))
    return urlunsplit((p.scheme,p.netloc,p.path,p.query,''))



class PublicReadError(ValueError):
    pass


def read_failure(exc):
    if isinstance(exc,PublicReadError):return str(exc)
    if isinstance(exc,(socket.timeout,TimeoutError)):return '读取超时'
    if isinstance(exc,ssl.SSLError):return 'HTTPS证书或握手失败'
    if isinstance(exc,socket.gaierror):return '域名解析失败'
    if isinstance(exc,ConnectionError):return '连接失败或被远端关闭'
    if isinstance(exc,ValueError):
        allowed=('公开来源必须为无凭证的 HTTPS 地址','公开检索禁止访问内网或保留地址','不支持的原文类型','没有可读文本；扫描件需要OCR','原文超过读取上限')
        if str(exc) in allowed:return str(exc)
    return '正文解析或网络读取失败（'+type(exc).__name__+'）'


def fetch_public(url, headers=None, _visited=None):
    visited=tuple(_visited or ())
    if url in visited or len(visited)>=4:raise PublicReadError('重定向循环或超过3跳')
    p, address = public_target(url)
    connection = PinnedHTTPS(p.hostname, address)
    try:
        connection.request('GET', urlunsplit(('', '', p.path or '/', p.query, '')),
                           headers={'User-Agent':'CoGame-Research/1.0','Accept-Encoding':'identity','Accept':'text/html,application/pdf,text/plain;q=0.9,*/*;q=0.5','Accept-Language':'zh-CN,zh;q=0.9', **(headers or {})})
        response = connection.getresponse()
        if response.status in (301,302,303,307,308):
            location=response.getheader('Location')
            if not location:raise PublicReadError('重定向缺少目标地址')
            target=urljoin(url,location)
            public_target(target)
            return fetch_public(target,None,(*visited,url))
        if response.status!=200:raise PublicReadError('HTTP '+str(response.status))
        data = response.read(MAX_BYTES + 1)
        require(len(data) <= MAX_BYTES, '原文超过读取上限')
        encoding=response.getheader('Content-Encoding','identity').lower()
        if encoding=='gzip':
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as compressed:data=compressed.read(MAX_BYTES+1)
        elif encoding=='deflate':data=zlib.decompressobj().decompress(data,MAX_BYTES+1)
        elif encoding!='identity':raise PublicReadError('不支持的压缩格式：'+encoding[:12])
        require(len(data)<=MAX_BYTES,'原文超过读取上限')
        return data, response.getheader('Content-Type', '')
    finally:
        connection.close()


def read_document(url, fetcher=fetch_public):
    data, content_type = fetcher(url)
    digest = hashlib.sha256(data).hexdigest()
    segments = []; published=None
    if 'pdf' in content_type.lower() or data.startswith(b'%PDF'):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        require(len(reader.pages) <= 120, 'PDF超过120页，请拆分')
        for n, page in enumerate(reader.pages, 1):
            segments.append(dict(locator=f'第{n}页', text=(page.extract_text() or '')[:20000]))
    else:
        require('html' in content_type.lower() or content_type.lower().startswith('text/'), '不支持的原文类型')
        charset = re.search(r'charset=["\s]*([\w-]+)', content_type, re.I)
        encoding = charset.group(1) if charset else 'utf-8-sig'
        try:
            body = data.decode(encoding)
        except (UnicodeError, LookupError):
            body = data.decode('gb18030', errors='replace')
        if 'html' in content_type.lower():
            # Only explicit publisher metadata; dates in URL paths or event text are not publication dates.
            meta=re.search(r'<meta\b[^>]*(?:property|name)=["\'](?:article:published_time|pubdate|publishdate|date)["\'][^>]*content=["\'](\d{4}-\d{2}-\d{2})',body,re.I)
            if not meta:
                meta=re.search(r'"datePublished"\s*:\s*"(\d{4}-\d{2}-\d{2})',body)
            if meta:
                from datetime import date
                try:published=date.fromisoformat(meta.group(1)).isoformat()
                except ValueError:pass
            parser = PageText(); parser.feed(body); body = ''.join(parser.parts)
        segments = [dict(locator=f'正文行{n}', text=line.strip()[:6000])
                    for n, line in enumerate(body.splitlines(), 1) if line.strip()]
    require(any(s['text'].strip() for s in segments), '没有可读文本；扫描件需要OCR')
    bounded=[];remaining=120000
    for segment in segments[:400]:
        if remaining<=0:break
        text=segment['text'][:remaining]
        bounded.append(dict(segment,text=text));remaining-=len(text)
    # Original bytes are archived as a bounded base64 snapshot by ResearchDocuments.
    return dict(url=url, digest=digest, contentType=content_type, segments=bounded,published=published,
                truncated=len(segments)>len(bounded) or sum(len(s['text']) for s in segments)>120000,
                readAt=datetime.now(timezone.utc).isoformat(), byteLength=len(data)), data


class BraveSearch:
    """Uses the published Brave Web Search contract; credentials never reach sources."""
    def __init__(self, cfg, fetcher=fetch_public):
        self.key_env = cfg.get('apiKeyEnv', 'BRAVE_SEARCH_API_KEY')
        self.fetcher = fetcher
        self.domains = cfg.get('allowedDomains', ['gov.cn'])
        require(isinstance(self.domains,list) and self.domains and all(
            isinstance(d,str) and re.fullmatch(r'[a-zA-Z0-9.-]+', d) for d in self.domains), '来源域名白名单无效')

    def allowed(self, url):
        try:
            p = urlsplit(url); host = p.hostname or ''
            return p.scheme == 'https' and not p.username and not p.password and any(
                host == d or host.endswith('.' + d) for d in self.domains)
        except ValueError:
            return False

    def search(self, query, limit=3):
        key = os.environ.get(self.key_env)
        require(key, '未配置搜索服务密钥：' + self.key_env)
        require(type(limit) is int and 1 <= limit <= 5, '单次搜索数量超限')
        q = query[:400] + ' (' + ' OR '.join('site:' + d for d in self.domains) + ')'
        raw, _ = self.fetcher('https://api.search.brave.com/res/v1/web/search?' + urlencode(
            {'q':q, 'count':limit, 'extra_snippets':'true'}), {'Accept':'application/json','X-Subscription-Token':key})
        entries = json.loads(raw).get('web', {}).get('results', [])
        require(isinstance(entries, list), '搜索响应无效')
        return [dict(url=e['url'], title=str(e.get('title',''))[:300],
                     published=e.get('page_age'), snippet=str(e.get('description',''))[:1000])
                for e in entries[:limit] if isinstance(e,dict) and self.allowed(e.get('url',''))]


class ResearchDocuments:
    def __init__(self, store):
        self.store = store
        with store.connection() as c:
            c.execute('CREATE TABLE IF NOT EXISTS research_documents (id TEXT PRIMARY KEY, body TEXT, snapshot BLOB)')

    def archive(self, document, raw):
        require(hashlib.sha256(raw).hexdigest() == document['digest'], '原文摘要不一致')
        sid = hashlib.sha256((document['url'] + document['digest']).encode()).hexdigest()
        document = dict(document, id=sid)
        with self.store.connection() as c:
            c.execute('INSERT OR IGNORE INTO research_documents VALUES (?,?,?)',
                      (sid, json.dumps(document,ensure_ascii=False), raw))
        return document


class BaiduSearch(BraveSearch):
    """Qianfan search returns references; only original allowed URLs are read."""
    def __init__(self,cfg,opener=None):
        super().__init__(cfg)
        self.key_env=cfg.get('apiKeyEnv','BAIDU_SEARCH_API_KEY')
        self.search_sites=cfg.get('searchSites',[])
        require(isinstance(self.search_sites,list) and len(self.search_sites)<=100 and all(
            isinstance(s,str) and re.fullmatch(r'[a-zA-Z0-9.-]+',s) for s in self.search_sites),'百度定向站点配置无效')
        self.opener=opener

    def search(self,query,limit=3):
        from urllib.request import Request,build_opener
        from co.evidence import NoRedirect
        key=os.environ.get(self.key_env)
        require(key,'未配置百度搜索密钥')
        require(type(limit) is int and 1<=limit<=5,'单次搜索数量超限')
        body={'messages':[{'role':'user','content':query[:400]}],
              'search_source':'baidu_search_v2','resource_type_filter':[{'type':'web','top_k':min(20,max(10,limit*4))}]}
        if self.search_sites:body['search_filter']={'match':{'site':self.search_sites}}
        request=Request('https://qianfan.baidubce.com/v2/ai_search/web_search',json.dumps(body,ensure_ascii=False).encode(),
                        headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        with (self.opener or build_opener(NoRedirect())).open(request,timeout=30) as response:
            raw=response.read(MAX_BYTES+1)
        require(len(raw)<=MAX_BYTES,'百度搜索响应过大')
        result=json.loads(raw)
        require(not result.get('code') or str(result['code']) in ('0','200'),'百度搜索返回业务错误')
        entries=result.get('references',[])
        require(isinstance(entries,list),'百度搜索响应无效')
        return [dict(url=e['url'],title=str(e.get('title',''))[:300],published=e.get('date'),
                     snippet=str(e.get('content',e.get('snippet','')))[:1000],provider='baidu')
                for e in entries if isinstance(e,dict) and self.allowed(e.get('url',''))][:limit]


def create_public_search(cfg):
    return BaiduSearch(cfg) if cfg.get('provider')=='baidu' else BraveSearch(cfg)


def public_sources_config(spec):
    if not spec or not spec.get('webResearch'):
        return None
    cfg = spec['webResearch']
    require(isinstance(cfg,dict) and cfg.get('provider') in ('brave','baidu'), '未知公开网络搜索服务')
    return cfg
