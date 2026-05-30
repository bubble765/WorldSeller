# Validation Product Set

目标：
- 为 `Japan / Germany` 的国家记忆验证提供 apparel-only 多商品测试集
- 当前默认索引 `index.json` 仅包含服饰类与 wearable apparel accessories
- 覆盖 2 个产品簇：
  - `uv_outerwear_layers`
  - `uv_close_to_skin_wearables`
- 所有样本都附带真实来源 URL，避免凭空编造

使用方式：
- 单个运行：`python main.py data/products/validation/<file>.json --no-debate`
- 批量运行：按本目录下 `index.json` 顺序逐个执行
- 批量运行脚本：`python scripts/run_validation_suite.py`
- 历史混合集索引保留在 `index_mixed_legacy.json`

验证重点：
- 同国跨服饰商品是否沉淀稳定 pattern
- 同簇商品是否复用已有 procedural / risk / positioning 经验
- outerwear 经验迁移到贴身层或 wearable accessory 时是否会过拟合
- 不同 wearable family 是否因 scope 限制而避免串记忆

说明：
- 这些文件遵循 `ProductInput` 所需字段
- `source_urls`、`validation_notes`、`cluster` 等是附加元数据，供人和后续脚本使用
- 新增样本可附带 `product_family`、`function_tags`、`use_case_tags`，作为后续 apparel taxonomy 改造的预埋元数据
