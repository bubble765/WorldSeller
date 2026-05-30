from pydantic import BaseModel, Field
from typing import Literal


class CulturalRisk(BaseModel):
    risk_type: Literal[
        "cultural",
        "platform_compliance",
        "functional_claim",
        "image",
        "sizing",
    ]
    severity: Literal["low", "medium", "high"]
    description: str
    action: str = Field(description="建议的处理方式")
    evidence: list[str] = Field(default_factory=list, description="支撑风险判断的依据")
