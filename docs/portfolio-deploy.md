# ChatBI 作品集页运行与接入

本目录提供一个独立的项目展示页，供个人博客嵌入或链接使用。它复用 ChatBI 本地服务的 `/ask` 和 `/attribute` 接口，展示页本身不含生产凭证，也不包含写业务数据的工具。

## 本地预览

在仓库根目录启动。首次运行前可按 `README.md` 安装依赖并配置数据库。项目默认使用 SQLite；如本机已配置用户指定的 PostgreSQL，可通过 `DATABASE_URL` 连接该库。启动时仅在 `ALLOW_SYNTHETIC_SEED=true` 且目标表为空时写入本项目合成数据。不要把真实业务库配置给此演示项目。

```powershell
cd <project-directory>
.\.venv\Scripts\Activate.ps1
$env:ALLOW_SYNTHETIC_SEED = "true"
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
```

浏览 `http://127.0.0.1:8000/portfolio/` 查看作品集页，`http://127.0.0.1:8000/` 打开原问数工作台，`http://127.0.0.1:8000/docs` 查看 API。交互路径是点击“物流异常”预置问题，核对召回和 SQL，查看结果，再切换归因维度。页面问题长度限制沿用 API 的 4–500 字符范围。

停止服务后，SQLite 的合成数据仍保存在本地 Demo 数据库。评测和测试命令如下：

```powershell
python -m app.evaluate
python -m pytest
```

评测当前使用 `synthetic-chatbi-2026-12-09-v2`、3,600 条确定性合成订单、LLM 关闭、本地关键词召回、确定性 SQL 模板和固定七天窗口。单条通过需同时满足指标、维度、执行和排序结果匹配。仓库在 2026-12-09 的已记录结果为 12/12。此结果只描述 12 条手工黄金问题，不代表生产准确率。

## 截图与短演示

- 桌面截图可在作品集页首屏记录业务问题与流程，再在交互演示区完成一次“物流异常”问答并展开执行轨迹。
- 手机截图可使用浏览器窄屏设备模拟，重点记录预置问题、SQL 检查卡片与归因表格的纵向布局。
- 2–3 分钟录屏按“运营问题 → 预置问题 → 三路召回 → SQL 与 AST/EXPLAIN → 查询行 → 切换站点或 SKU → 贡献排序与时间窗”完成。录屏前先启动本地 API，并确认问题结果已加载。
- 分享截图时只截本地合成数据页面，不展示 `.env`、数据库连接串或其他项目窗口。

当前页面是原生 HTML/CSS/JavaScript，无打包器、Node 服务或外部图像依赖。字体采用系统回退栈，服务运行无需连接模型服务。

## 页面结构

```text
portfolio/
  index.html
  assets/
    portfolio.css
    portfolio.js
docs/
  portfolio-deploy.md
app/api.py                # 注册 /portfolio/ 与静态资源路由
```

作品集入口有 `/portfolio/` 和面向统一门户的 `/chatbi/`。后者通过 `/chatbi/assets/*`、`/chatbi/ask`、`/chatbi/attribute` 提供子路径资源与 API，并通过 `/chatbi/health` 返回数据库类型和合成订单数。既有 `/`、`/static/*`、`/ask` 与 `/attribute` 保留。

## 博客接入方式

当前项目没有绑定到特定博客框架。以下是可选接入方式：

1. **同源子路径**：统一门户将 `/chatbi/` 前缀保留并代理到 ChatBI 回环端口，页面、静态资源和 API 共享同源。
2. **链接跳转**：博客项目卡片链接到统一门户的 ChatBI 子路径。
3. **iframe 嵌入**：需要目标博客允许嵌入内容，并在代理层设置一致的源和安全策略。

选择方式时，需要按目标博客的路径规则与发布流程调整。

## 统一门户子路径接入状态

ChatBI 计划由统一门户部署在 `showcase.shuhong.icu/chatbi/`。DNS、TLS 和 OpenResty 由统一门户部署方负责。ChatBI 不改统一站点配置。

ChatBI 容器只发布到主机回环地址 `127.0.0.1:18086`，使用独立 SQLite 文件保存合成订单，不引用在线 PostgreSQL。容器关闭 LLM 配置，使用只读根文件系统、有限内存和进程数。配置反向代理时应保留 `/chatbi/` 前缀，转发到 `http://127.0.0.1:18086`。

反向代理就绪后，先验收 `GET /chatbi/`、静态资源、`POST /chatbi/ask`、`GET /chatbi/attribute` 和 `GET /chatbi/health`。健康响应中的 `orders` 和 `database` 应显示合成数据状态。部署和证书验收由统一门户维护者负责。

## Public deployment boundary

This deployment uses only synthetic data and a dedicated SQLite file. It does not connect to PostgreSQL or a production model provider. Do not commit server addresses, credentials, database URLs, certificates, runtime database files, or `.env` files. Keep the application port bound to loopback and expose it only through a separately configured HTTPS reverse proxy.
