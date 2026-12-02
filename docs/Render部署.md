# Render 部署

这是单实例、多用户独立工作区托管版本。运行 Docker Web Service，选择新加坡区域，持久磁盘挂载到 `/var/data`（至少 1 GB），健康检查路径 `/healthz`。仓库 `render.yaml` 给出了 Starter 付费实例配置；创建服务前确认页面所列费用。没有磁盘时重新部署会丢失数据库，不适合保存研究任务。

Docker 会构建欢迎页，并安装 Python 和 Node 运行环境。本机 Windows 加密凭证、数据库、原始报告和日志不会进入构建内容。本地研究记录不会自动迁移到线上。

在 Render 环境变量中填写以下值，不能写入 GitHub：

| 变量 | 含义 |
| --- | --- |
| COGAME_ADMIN_USERNAME | 兼容引导用的普通账号用户名（已有账号可移除） |
| COGAME_ADMIN_PASSWORD | 兼容引导用的普通账号密码（已有账号可移除） |
| COGAME_INTERACTION_MODEL_API_KEY | DeepSeek 交互服务密钥 |
| COGAME_RESEARCH_MODEL_API_KEY | DeepSeek 自动研究密钥 |
| BAIDU_SEARCH_API_KEY | 百度千帆搜索密钥 |
| COGAME_DATA_DIR | `/var/data` |

Render 自动提供 `PORT` 和 `RENDER_EXTERNAL_URL`。使用自定义域名时额外设置 `COGAME_PUBLIC_ORIGIN=https://你的域名`；只有这个来源能通过浏览器提交操作。不要信任客户端自行填写的转发头。平台须负责 HTTPS 终止，不要把容器 HTTP 端口单独暴露到互联网。

开放普通用户注册，公网禁止旧 `/auth/setup` 接口。兼容环境变量可在空数据库预建一个普通账号。密码经过 PBKDF2 哈希后存储，登录会话使用 Secure、HttpOnly、SameSite=Strict Cookie。已有数据库不会因为修改管理员环境变量而覆盖账号；当前没有自助找回密码功能。持久保存后可从环境变量中移除首次初始化用的管理员密码，但应保留安全备份。账号权限平等，新用户使用 users 子目录内的独立数据库；旧账号原数据保留。后台汇总见《账号登录.md》。持久磁盘必须覆盖整个 /var/data，包含 users 子目录。

上线验证顺序：检查构建日志；访问 `/healthz`；登录工作台；分别测试交互模型、百度搜索和自动研究；重启服务验证账号与研究记录仍在。研究工作在同一实例后台运行，重启可能中断正在执行的任务，需在工作台检查并恢复。不要启用多实例扩容共享 SQLite。

运行验证：`npm run build`，`npm run test:python`。本机没有 Docker 时不能宣称已完成容器构建验证，需以 Render 实际构建和上线结果为准。
