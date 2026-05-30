# WorldSeller 运行说明

本文档用于说明如何在本地启动 WorldSeller 的前后端系统。

## 1. 环境要求

- Python 3.11 或 3.12
- Node.js 18 或更高版本
- npm

说明：
- 当前项目代码可以在 Python 3.13 下尝试运行，但为了减少三方依赖兼容问题，建议优先使用 Python 3.11 / 3.12。
- 前端基于 Next.js，首次运行需要安装 npm 依赖。

## 2. 项目结构

- 后端入口：`backend/api/app.py`
- 前端目录：`frontend/`
- 默认后端地址：`http://127.0.0.1:8000`
- 默认前端地址：`http://127.0.0.1:3000`

## 3. 后端安装

在项目根目录执行：

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

如果你已经有 `.venv`，可以直接激活后安装：

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

## 4. 后端启动

在项目根目录执行：

```bash
source .venv/bin/activate
python -m uvicorn backend.api.app:app --reload --host 127.0.0.1 --port 8000
```

启动成功后，可访问健康检查接口：

```text
http://127.0.0.1:8000/api/v1/health
```

## 5. 前端安装

进入前端目录执行：

```bash
cd frontend
npm install
```

## 6. 前端启动

在 `frontend/` 目录执行：

```bash
npm run dev
```

启动成功后，浏览器访问：

```text
http://127.0.0.1:3000
```

## 7. 启动顺序建议

建议按以下顺序启动：

1. 先启动后端
2. 再启动前端
3. 打开前端页面进行交互

## 8. 数据与运行说明

- 项目使用本地 SQLite 数据库保存运行状态与记忆信息
- 项目使用 `data/` 目录中的国家 profile、知识库、趋势数据、竞品评论和规则文件
- 若删除 `output/`、`.next/`、`__pycache__/` 等目录，不影响代码本身运行，系统会在后续重新生成相关产物
- 若删除数据库或记忆相关持久化文件，系统仍可启动，但历史运行记录和已沉淀记忆会丢失

## 9. 可能需要的环境变量

项目通过根目录 `.env` 读取配置。常见变量包括：

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `ANTHROPIC_API_KEY`
- `HUNYUAN_API_KEY`
- `HUNYUAN_BASE_URL`
- `DATABASE_URL`
- `PUBLIC_BASE_URL`

如未配置对应模型服务密钥，涉及模型调用的功能将无法正常执行。

## 10. 常见问题

### 10.1 后端启动时报缺少依赖

请确认已激活虚拟环境，并执行：

```bash
pip install -r requirements.txt
```

### 10.2 前端启动时报缺少依赖

请在 `frontend/` 目录执行：

```bash
npm install
```

### 10.3 页面可以打开但分析失败

这通常意味着：

- 模型 API Key 未配置
- `.env` 中模型地址不可用
- 后端依赖未完整安装
- 数据库或本地数据文件被删除

请优先检查后端终端日志。
