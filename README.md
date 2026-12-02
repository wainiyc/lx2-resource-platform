# 林西县第二小学教学资源平台（Flask 版）

面向小学教师的教学资源共享平台。教师可浏览、实时搜索、三维筛选（资源分类/年级/学科）、下载资源与弹窗预览视频；管理员在后台维护学科、年级、分类并上传管理资源。后端 Python Flask + MySQL（gunicorn + Nginx），前端三个单文件 HTML（内联 CSS/JS，无构建步骤），响应式适配手机与电脑。

> 本项目迁移自 `D:\Workbuddy\林西县第二小学教学资源平台`，源目录保持原样作为回退。
> 注意：本仓库为**公开**仓库——代码含默认口令 `admin123` 与初始化前临时 secret 常量（非真实凭据），**部署后请务必修改默认口令**。

## 技术栈

- 后端：Python 3.10+、`Flask>=2.2`、`PyMySQL>=1.1.0`、`gunicorn>=21.2.0`
- 数据库：MySQL 5.7/8.0（初始化向导自动建库建表）；`db.py` 也兼容 SQLite 便于本地自检
- 前端：三个单文件 HTML（内联 CSS + JS），无构建步骤
- 部署：宝塔面板（Linux）+ gunicorn + Nginx 反向代理，经 frp 内网穿透对外访问

## 快速开始

```bash
pip install -r requirements.txt

# 方式一：本地调试
python src/wsgi.py            # http://127.0.0.1:5000

# 方式二：gunicorn（生产）
gunicorn -w 2 -b 127.0.0.1:5000 wsgi:app

# 首次访问 init.html 填数据库连接信息 → 测试连接 → 开始初始化
# 初始化完成后访问 index.html（前台）与 admin.html（后台，默认口令 admin123）
```

> 生产部署详见 [宝塔面板部署文档](docs/宝塔面板部署文档.md) 与 [部署操作手册](docs/部署操作手册_一次成功版.md)；部署后自检用 `tools/部署自检.sh`。

## 目录结构

| 路径 | 用途 |
|---|---|
| `src/` |  Web 根：`app.py`/`db.py`/`wsgi.py` + 三个 HTML（与旧代码逐字节一致） |
| `docs/` | 系统功能与需求说明、宝塔部署文档、部署操作手册、需求记录、对话交接文档（**已过时**）、开发文档、AI 接管文档、版本总览 |
| `tools/` |  `部署自检.sh`（部署后自检） |
| `tests/` |  `selfcheck.py`（静态自检） |
| `releases/v1.3.0/` | 版本快照、校验和、部署包 |

## 版本

当前 `v1.3.0`（2026-11-07 部署联调完成）。版本号分散在 `app.py::APP_VERSION`、`admin.html::CLIENT_VERSION`、`系统功能与需求说明.md`、部署包名四处，须保持一致；`api/version` 与响应头 `X-App-Version` 均返回它。**改代码后必须重启 Python 项目**（gunicorn 不会热加载）。

## 自检

```bash
python tests/selfcheck.py
```

六场景静态自检；本机无 MySQL 时运行时验证标注「待确认」。
