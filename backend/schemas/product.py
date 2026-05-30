from pydantic import BaseModel, Field, model_validator
from typing import Literal


SupportedCategory = Literal["apparel"]
PreferredApparelProductFamily = Literal[
    "outerwear",
    "top",
    "pants",
    "shorts",
    "underwear",
    "footwear",
    "socks",
    "headwear",
    "scarf",
    "gloves",
]
LegacyOnlyApparelProductFamily = Literal[
    "skirt",
    "dress",
    "arm_sleeve",
    "accessory_textile",
]
ApparelProductFamily = PreferredApparelProductFamily | LegacyOnlyApparelProductFamily
ApparelFunctionTag = Literal[
    "uv_protection",
    "cool_touch",
    "quick_dry",
    "packable",
    "wash_durability",
    "water_repellent",
    "windproof",
    "waterproof",
    "breathable",
    "abrasion_resistant",
    "stretch",
    "size_sensitive",
    "heat_shield",
]
ApparelUseCaseTag = Literal[
    "commute",
    "office_casual",
    "sports",
    "travel",
    "driving",
    "outdoor_walk",
    "cycling",
    "outdoor_work",
    "dailywear",
]


class ProductInput(BaseModel):
    class ProductImageInput(BaseModel):
        filename: str = Field(default="", description="原始文件名")
        media_type: str = Field(default="", description="MIME type，如 image/jpeg")
        data_url: str = Field(default="", description="浏览器上传时的 data URL")

    title: str = Field(description="商品标题")
    description: str = Field(default="", description="商品描述")
    materials: list[str] = Field(default_factory=list, description="材质列表，如 ['92% Polyamide', '8% Elastane']")
    certifications: list[str] = Field(default_factory=list, description="认证列表，如 ['UPF 50+', 'OEKO-TEX']")
    platform: str = Field(default="Amazon", description="目标平台")
    target_markets: list[str] = Field(default_factory=list, description="目标国家，如 ['US', 'Japan', 'France']")
    image_description: str = Field(default="", description="商品图片描述")
    image_inputs: list[ProductImageInput] = Field(default_factory=list, description="可选：前端上传的图片")
    image_paths: list[str] = Field(default_factory=list, description="可选：后端已保存的图片路径")
    image_urls: list[str] = Field(default_factory=list, description="可选：可被外部模型访问的图片 URL")
    image_fingerprints: list[str] = Field(default_factory=list, description="可选：图片内容指纹")
    price_usd: float | None = Field(default=None, description="参考售价（美元）")
    category: SupportedCategory | None = Field(default=None, description="可选：预标注大类，第一版仅支持 apparel")
    subcategory: str = Field(default="", description="可选：兼容旧字段")
    product_family: ApparelProductFamily | None = Field(default=None, description="可选：服饰主族标签")
    product_family_secondary: list[ApparelProductFamily] = Field(default_factory=list, description="可选：次级族标签")
    function_tags: list[ApparelFunctionTag] = Field(default_factory=list, description="可选：功能标签")
    use_case_tags: list[ApparelUseCaseTag] = Field(default_factory=list, description="可选：场景标签")

    @model_validator(mode="after")
    def validate_minimum_context(self) -> "ProductInput":
        if not self.title.strip():
            raise ValueError("商品标题不能为空")
        if not self.description.strip():
            raise ValueError("商品描述不能为空")

        return self


class ProductProfile(BaseModel):
    class FunctionTagCandidate(BaseModel):
        phrase: str = Field(description="原始功能短语")
        normalized_candidate: str = Field(description="归一化候选名")
        source_field: str = Field(description="候选来源字段，如 core_functions")
        action: Literal["map_existing", "suggest_new_tag"] = Field(description="建议动作")
        mapped_tag: str = Field(default="", description="若可映射到现有 tag，则填写")
        reason: str = Field(default="", description="为什么建议映射或新增")

    product_id: str = Field(description="商品唯一标识")
    title: str
    category: str = Field(default="apparel", description="商品品类；第一版运行时只对 apparel 做稳定优化")
    subcategory: str = Field(default="", description="兼容旧字段；第一版默认存主 product_family")
    product_family: str = Field(default="outerwear", description="服饰主族标签")
    product_family_secondary: list[str] = Field(default_factory=list, description="可弱召回的次级族标签")
    product_family_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    function_tags: list[str] = Field(default_factory=list, description="功能标签")
    function_tag_candidates: list[FunctionTagCandidate] = Field(default_factory=list, description="动态发现的功能标签候选")
    use_case_tags: list[str] = Field(default_factory=list, description="场景标签")

    # 核心功能与特性
    core_functions: list[str] = Field(description="核心功能，如 UV防护、接触冷感")
    visual_features: list[str] = Field(description="视觉特征，如 轻薄透感、长款遮臀")
    selling_points_raw: list[str] = Field(description="原始卖点，未经本地化")

    # 可修改资产
    modifiable_assets: dict[str, bool] = Field(
        default_factory=lambda: {
            "listing_title": True,
            "listing_bullets": True,
            "product_images": True,
            "ad_keywords": True,
            "short_video_script": True,
            "pricing": True,
            "packaging_language": True,
        }
    )

    # 不可修改事实
    non_editable_facts: list[str] = Field(
        description="不可更改的产品事实，如材质成分、认证数值"
    )

    # 风险敏感声明
    risk_sensitive_declarations: dict[str, str] = Field(
        default_factory=dict,
        description="需要特别注意的功效声明，如 UV宣称、冷感宣称"
    )

    # 原始输入
    materials: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    target_markets: list[str] = Field(default_factory=list)
