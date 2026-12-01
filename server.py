"""薄入口：从 co.server 导入并运行。保留在根目录方便 `python server.py` 直接启动。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from co.server import run  # noqa: E402

if __name__ == '__main__':
    import argparse
    args = argparse.ArgumentParser()
    args.add_argument('--config', type=Path, default=ROOT / 'examples/regions.json')
    args.add_argument('--catalog', type=Path)
    args.add_argument('--model-config', type=Path)
    args.add_argument('--deployment', type=Path)
    args.add_argument('--import-sqlite', type=Path)
    args.add_argument('--search-provider', type=Path)
    args.add_argument('--account-login', action='store_true')
    args.add_argument('--db')
    args.add_argument('--port', type=int, default=8765)
    opts = args.parse_args()
    run(opts.config, opts.catalog, opts.db, opts.port, opts.model_config, opts.deployment, opts.import_sqlite, opts.search_provider, opts.account_login)
