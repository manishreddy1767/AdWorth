
from pydantic import BaseModel, Field


class FrameObservation(BaseModel):
    timestamp_ms: int = Field(ge=0)
    description: str
    visible_text: list[str] = Field(default_factory=list)


class CreativeAnalysis(BaseModel):
    media_type: str
    description: str

    visible_text: list[str] = Field(default_factory=list)
    products: list[str] = Field(default_factory=list)
    brands: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    calls_to_action: list[str] = Field(default_factory=list)
    offers: list[str] = Field(default_factory=list)
    visual_elements: list[str] = Field(default_factory=list)

    opening_scene: str | None = None
    closing_scene: str | None = None

    frame_observations: list[FrameObservation] = Field(
        default_factory=list
    )

    limitations: list[str] = Field(default_factory=list)

