# CoGame 技术栈（Tech Stack）

更新日期：2026-11-17。技术方向：**新增 Web、接口契约及服务编排优先使用 TypeScript；保留 Python 计算能力并渐进迁移。** 下文明确区分已实现与规划，本文不表示代码迁移已经完成。

## 当前实现：来自代码的事实

| 层 | 当前技术与职责 | 实现依据 |
|---|---|---|
| 后端入口 | Python 标准库 HTTP 服务，解析参数、认证并分发接口 | [server.py](../server.py) 的主入口、`run`、`Handler` |
| 组织与角色模型 | Node.js 原生 ES Modules，校验组织、关系、授权及角色投影；由 Python 子进程调用 | [model.mjs](../model/model.mjs) 的 `createModel`、[cli.mjs](../model/cli.mjs)、[server.py](../server.py) 的 `model` |
| 浏览器界面 | HTML、CSS、原生 JavaScript，组合任务和资料工作台 | [task.html](../web/task.html)、[intake.html](../web/intake.html)、[workbench.js](../web/workbench.js)、[workbench.css](../web/workbench.css) |
| 任务与实验 | Python，负责提案、版本冻结、交互、环境推进、账本与回放 | [tasks.py](../co/tasks.py)、[interactions.py](../co/interactions.py)、[simulation.py](../co/simulation.py)、[simulate.py](../co/simulate.py)、[workbench.py](../co/workbench.py) |
| 数值求解 | Python，算法路由、有限博弈求解与机制搜索；使用精确有理数 | [solve.py](../co/solve.py)、[benchmarks.py](../co/benchmarks.py)、[mechanism.py](../co/mechanism.py) |
| 模型接入 | Python `urllib` 请求 Chat Completions 风格服务，校验范围和外发字段，支持失败降级 | [model_services.py](../co/model_services.py) 的 `Models.call`、[模型配置示例](../examples/model-services.json) |
| 证据与解析 | Python；CSV、HTML 等使用标准库，XLSX、PDF、DOCX 使用 openpyxl、pypdf、python-docx | [evidence.py](../co/evidence.py)、[inputs.py](../co/inputs.py) |
| 数据库 | 开发模式 SQLite；部署模式以内存 SQLite 配合加密容器持久化 | [evidence.py](../co/evidence.py) 的 `connection`、[protection.py](../co/protection.py) 的存储实现 |
| 部署保护 | Python cryptography、TLS、角色密钥、签名核验与加密报告 | [protection.py](../co/protection.py)、[部署说明](../docs/商业部署与数据保护.md) |
| 启动与验证 | PowerShell 启动脚本、Python unittest、Node 测试及 Playwright 浏览器验收 | [start.ps1](../start.ps1)、[test_workbench.py](../tests/test_workbench.py)、[test_workbench_ui.cjs](../tests/test_workbench_ui.cjs)、[acceptance.test.mjs](../acceptance.test.mjs) |

欢迎页现已新增 React + TypeScript strict + Vite + Tailwind 工程：[页面](../src/App.tsx)、[工程配置](../package.json)、[构建配置](../vite.config.ts)。`npm run build` 输出欢迎页到 `dist/welcome`，由 Python 首页路由提供；原资料页移至 `/intake`。现有业务界面、领域模型和计算模块尚未迁移。许可证缺失时使用独立编写的翻转效果，官方 React Bits 组件接入状态见[欢迎页说明](../docs/欢迎页.md)。

## 项目目录结构

2026-11-17 整理后按功能分目录：

```
根目录 d:\新建文件夹\
├── server.py                    薄入口（from co.server import run）
├── start.ps1                    PowerShell 启动脚本（根保留）
├── package.json / vite.* / ts   Node 前端构建配置
├── acceptance.test.mjs          Node 验收测试（根保留，import './model/model.mjs'）
│
├── co/                          Python 核心包
│   ├── __init__.py
│   ├── server.py                HTTP 服务主入口（run/Handler）
│   ├── evidence.py              证据收集、解析、存储
│   ├── inputs.py                CSV/XLSX/PDF/DOCX/HTML 统一解析
│   ├── tasks.py                 提案构建、版本冻结、角色投影
│   ├── interactions.py          交互修改、运行、报告导出、求解
│   ├── simulation.py            仿真引擎 Environment（屏障式结算）
│   ├── simulate.py              仿真命令行入口 + FixedPolicy
│   ├── solve.py                 博弈结构诊断 + 求解路由
│   ├── benchmarks.py            精确求解器（Fraction 有理数）
│   ├── mechanism.py             协调机制参数网格搜索
│   ├── workbench.py             工作台汇总、比较、影响分析
│   ├── model_services.py        受控 LLM 调用边界
│   ├── protection.py            加密 Vault、签名审计链、TLS 部署
│   ├── repository.py            Repository Protocol（预留）
│   ├── api_contracts.py         HTTP/API 请求契约校验
│   └── services/                服务门面（预留扩展）
│
├── model/                       Node 组织与角色模型
│   ├── model.mjs                createModel：实体/关系/授权校验
│   └── cli.mjs                  命令行适配器（validate/read/can/budget）
│
├── web/                         前端静态业务页
│   ├── intake.html              角色资料工作台
│   ├── task.html                任务与实验工作台
│   ├── workbench.js             工作台增强 JS（原生）
│   └── workbench.css            工作台样式（原生）
│
├── scripts/                      工具脚本
│   ├── install-reactbits.mjs
│   ├── test-python.mjs
│   ├── test-welcome.mjs
│   ├── solve.ps1                基准求解命令行入口
│   ├── simulate.ps1             仿真命令行入口
│   ├── mechanism.ps1            机制搜索命令行入口
│   └── debug/                    历史排查脚本与字节码导出（非运行依赖）
│
├── tests/                        所有测试
│   ├── test_*.py (11)           Python unittest，ROOT = Path(__file__).resolve().parent.parent
│   ├── test_*.cjs (3)           Node UI 验证脚本
│   └── __init__.py              将 tests/ 加入 sys.path，支持跨测试文件裸 import
│
├── docs/                         解释性文档
│   ├── 任务定义.md
│   ├── 仿真与回放.md
│   ├── 协调机制比较.md
│   ├── 商业部署与数据保护.md
│   ├── 基准求解.md
│   ├── 欢迎页.md
│   ├── 网页工作台验收.md
│   └── 资料入口.md
│
├── constitution/                 宪章（使命/路线图/技术栈）
├── examples/                     组织模型、冻结任务、运行设置等 JSON 示例
├── fixtures/                     测试用 CSV/JSON/TXT 数据
├── var/                          运行时数据库（开发模式自动生成，已忽略提交）
└── src/                          React 源码（欢迎页组件）
```

注意事项：
- Python 业务模块统一 `import co.xxx`；根目录 `server.py` 是薄入口，`python server.py` 和 `python -m co.server` 等价。
- 组织模型通过 `subprocess.run(['node', ROOT/'model/cli.mjs', ...])` 从 Python 子进程调用。
- HTML/JS/CSS 移到 `web/`，但 HTTP 路由不变：GET `/workbench` 仍返回工作台页面。
- 所有 `unittest` 测试移到 `tests/` 后，测试文件之间用裸 `from test_xxx import ...`；`tests/__init__.py` 负责把 `tests/` 加入 `sys.path`，`ROOT = Path(__file__).resolve().parent.parent` 指向项目根。
- 开发模式的默认数据库写入 `var/`；可用 `--db` 指定其他路径。

## 目标技术选择：尚待实施

| 领域 | 默认方向 | 原因与限制 |
|---|---|---|
| Web 应用 | TypeScript + React + Vite | 用组件组织现有六区旅程；保持业务术语、角色范围和现有交互语义 |
| 服务编排与 API | Node.js + TypeScript + Fastify | 逐步承接认证、路由、配置和任务编排；权限校验必须留在服务端 |
| 共享契约 | TypeScript 类型 + JSON Schema；运行时校验器按工程兼容性选定 | 覆盖任务版本、证据、运行、报告及错误；Python 边界也必须校验，类型不能替代运行时验证 |
| 计算与文档解析 | 继续使用 Python，先通过显式协议接入 | 复用精确求解、环境结算及成熟解析库；是否迁移由业务收益和结果等价性决定 |
| 工程组织 | npm workspaces，提交锁文件，TypeScript strict | 建立明确的依赖边界、可重复安装及跨层类型检查 |
| 测试 | TypeScript 使用 Vitest，浏览器使用 Playwright，保留 Python unittest | 用现有案例建立迁移对照，优先检验权限、版本、数值与端到端行为 |
| 存储 | 近期保留 SQLite；生产并发需求确认后再评估 PostgreSQL | 不因语言迁移同时更换数据库；加密容器迁移需要独立安全设计 |

以上框架是项目拟采用的默认方向，实施前须检查版本、运行时要求和依赖兼容性。本宪章不固定未经验证的版本号。

## TypeScript 优先规则

1. 新增浏览器功能、共享数据契约、通用工具与服务编排默认写 TypeScript。
2. 先迁移组织模型和 CLI，再组件化界面，最后逐接口迁移后端编排；每阶段保留可回滚入口。
3. 不在 TypeScript 与 Python 中长期维护两套结算或求解规则。计算模块有唯一权威实现。
4. 金额、概率、分数及精确收益不能直接依赖 JavaScript 浮点数表达；跨边界使用经校验的十进制或分数字符串，并保留精确运算语义。
5. 保持冻结内容规范化和摘要算法稳定。跨语言测试必须验证版本 ID，不得因 JSON 序列化差异静默生成不同版本。
6. 密钥只由服务端环境或密钥设施注入。客户端类型定义不能携带私有计算输入；所有输出先做角色投影。
7. 新依赖须解决具体问题，写明维护与迁移成本；TypeScript 使用比例不作为独立成功指标。

## 服务边界与兼容要求

目标链路：浏览器 TypeScript → TypeScript API/授权层 → Python 计算或解析适配器 → 持久化适配器。

初期计算适配器可使用受控子进程和版本化 JSON 输入输出；若引入独立 Python 服务，再定义进程认证、超时、取消和资源上限。外部请求不允许直接访问 trusted-engine 完整任务接口。每个接口切换前验证旧输入兼容、错误状态、角色可见范围与关键结果一致。

迁移商业存储、签名、报告或模型外发时，必须保持命名空间、密钥边界、检查点验证和禁用开关语义。数据库升级需要备份、迁移验证与回滚方案。

## 当前本地运行方式

在项目根目录执行：

```powershell
.\start.ps1 -Config examples/regions.json -Catalog fixtures/task-public.json -Port 8765
```

访问 `http://127.0.0.1:8765/workbench`，使用终端分配的角色凭证。脚本优先使用 Codex 缓存 Python，否则使用 PATH 中的 Python；`node` 必须可执行。直接使用当前 Python 环境也可执行：

```powershell
python server.py --config examples/regions.json --catalog fixtures/task-public.json --port 8765
```

文档解析包安装在实际运行的 Python 环境中；商业部署另需 cryptography、证书及密钥配置。模型服务默认未启用，示例模型名和 endpoint 需要实际配置，不能视为开箱即用服务。完整运行边界见[资料入口](../docs/资料入口.md)及[部署说明](../docs/商业部署与数据保护.md)。

## 决策管理

2026-11-13：按欢迎页需求先落地独立前端切片，采用 React、TypeScript、Vite 与 Tailwind，复用 Python 业务入口。此范围调整先于组织模型迁移，不改变计算或数据库；回滚时恢复原首页路由及资料 iframe 路径即可。

2026-11-14：欢迎页、六区工作台及资料页统一为黑灰主题，大标题使用本机楷体。通过 [TypeScript React 增强入口](../src/legacy-enhancements.tsx) 给现有 HTML 页接入同一光标组件；[独立构建](../vite.legacy.config.ts) 输出浏览器可直接使用的 JS/CSS。官方 Custom Cursor 与 3D Letter Swap 均因未配置许可证而暂用明确标识的独立实现，授权安装及验证方式见[欢迎页说明](../docs/欢迎页.md)。

改变默认框架、数据库、计算边界或安全设计时，在本文件记录决定、理由、兼容影响和回滚方式，并同步[路线图](./roadmap.md)。使命与产品原则以[mission.md](./mission.md)为准。

2026-11-14：工作台采用右侧纵向导航与按功能分组的网格卡片；通过 TypeScript React portal 给现有楷体标题增加 Ghost Type 风格动画，并根据原按钮处理函数返回的 Promise 标记忙碌区块。此改动复用原业务状态与接口，属于渐进增强。Ghost Type 同样待许可证授权，当前使用明确标识的独立实现，详见[工作台说明](../docs/欢迎页.md)。
