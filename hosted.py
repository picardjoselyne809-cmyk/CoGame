"""Render entry point. Secrets are supplied only through runtime environment variables."""
import os
from pathlib import Path
from co.server import ROOT, run


def main():
    origin=os.environ.get('COGAME_PUBLIC_ORIGIN') or os.environ.get('RENDER_EXTERNAL_URL','')
    if not origin:
        raise ValueError('必须设置 RENDER_EXTERNAL_URL 或 COGAME_PUBLIC_ORIGIN')
    for key in ('COGAME_INTERACTION_MODEL_API_KEY','COGAME_RESEARCH_MODEL_API_KEY','BAIDU_SEARCH_API_KEY'):
        if not os.environ.get(key):raise ValueError(f'缺少环境变量：{key}')
    directory=Path(os.environ.get('COGAME_DATA_DIR','/var/data'))
    directory.mkdir(parents=True,exist_ok=True)
    run(ROOT/'examples/regions.json',None,str(directory/'cogame.sqlite'),int(os.environ.get('PORT','10000')),
        ROOT/'examples/models-hosted.json',search_provider=ROOT/'examples/search-baidu.json',
        account_login=True,public_origin=origin.rstrip('/'))


if __name__=='__main__':main()
