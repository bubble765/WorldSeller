# WorldSeller

WorldSeller 是一个面向跨境电商卖家的多国家本地化增长智能体系统。用户输入一个商品后，系统会联动美国、日本、德国、法国和 GCC 海湾市场五个国家智能体，结合本地消费偏好、平台规则、文化边界、趋势线索与历史经验，输出市场优先级、本地主打方向、内容建议和风险提醒。

这个项目是我为腾讯智能体比赛准备的作品，核心目标不是“翻译商品文案”，而是让一组具有不同国家 profile 的智能体像真实本地运营团队一样协作分析商品，并在持续分析中实现自学习、自进化。

## 核心亮点

- 多智能体协作：由 `ProductAgent`、五国 `CountryExpertAgent` 和 `DirectorAgent` 分层协作
- 国家 profile 差异化：每个国家智能体依据不同市场的消费偏好、平台规则、文化与气候场景做判断
- 第二层并行分析：五个国家专家并行执行，再进入总监主导的辩论环节
- 自学习、自进化：系统会从新分析中沉淀经验，让国家智能体逐步形成长期市场记忆
- 可解释工作流：保留 `memory_context`、`web_research`、`debate_details`、`report` 等中间产物，便于展示和复核

## 系统工作流

1. 用户提交商品标题、描述、材质、认证、价格、图片等信息
2. `ProductAgent` 生成结构化商品画像 `ProductProfile`
3. 五个国家智能体并行读取本国 profile、知识库、历史记忆与趋势/评论数据
4. 国家智能体分别调用趋势匹配、竞品评论挖掘、文化风险审查、本地化内容生成等 skill
5. `DirectorAgent` 发起辩论，对优先级、风险和资源取舍进行交叉验证
6. 系统输出国家排序、本地主打方向、内容建议、风险清单与执行建议
7. 分析结果回写记忆系统，支持后续商品稳定命中并调用历史经验

## 目录说明

- `backend/`：后端 API、Agent、Skill、Workflow、Memory、数据模型
- `frontend/`：Next.js 前端工作台
- `data/`：国家 profile、知识库、趋势、竞品评论、规则、seed memory
- `scripts/`：验证和实验脚本
- `deliverables/competition/`：比赛使用的作品简介、说明文档和路演材料

## 本地运行

运行方式见：

- [README_run.md](/Users/bubble/CodeBuddy/WorldSeller/README_run.md)

简要步骤如下。

### 后端

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn backend.api.app:app --reload --host 127.0.0.1 --port 8000
```

### 前端

```bash
cd frontend
npm install
npm run dev
```

默认访问地址：

- 前端：`http://127.0.0.1:3000`
- 后端：`http://127.0.0.1:8000`

## 仓库说明

为了控制仓库体积并避免上传本地运行环境，本仓库默认不包含以下内容：

- Python 虚拟环境 `.venv`
- 前端依赖目录 `frontend/node_modules`
- Next.js 构建缓存 `frontend/.next`
- 运行产物 `output`
- 本地数据库与缓存文件
- `.env` 中的本地密钥配置

如需运行，请根据 `requirements.txt`、`frontend/package.json` 和 `README_run.md` 在本地重新安装依赖。

## 比赛材料

比赛相关材料位于：

- `deliverables/competition/WorldSeller_作品简介.md`
- `deliverables/competition/WorldSeller_作品说明文档.docx`
- `deliverables/competition/WorldSeller_路演稿.html`

## License

当前仓库未单独声明开源许可证。如需公开传播或二次使用，请先联系作者确认。
