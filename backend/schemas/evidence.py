from pydantic import BaseModel, Field
from typing import Literal


class Evidence(BaseModel):
    type: Literal[
        "knowledge_base",
        "trend",
        "competitor_review",
        "platform_rule",
        "model_inference",
        "accumulated_memory",
        "system_fallback",
    ]
    source: str = Field(description="具体来源，如文件名、关键词、评论片段")
    content: str = Field(description="支撑建议的具体内容片段，不能只有分数")
    confidence: Literal["low", "medium", "high"] = "medium"
