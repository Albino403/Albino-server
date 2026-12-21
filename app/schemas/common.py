from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    """JSON은 camelCase(frameId), 파이썬 코드는 snake_case(frame_id)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class BBox(CamelModel):
    """원본 프레임 기준 픽셀 좌표, 원점은 왼쪽 위."""

    x: int
    y: int
    width: int
    height: int
