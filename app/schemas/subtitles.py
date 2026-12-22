from pydantic import Field

from app.schemas.common import CamelModel


class ReadUrlResponse(CamelModel):
    token: str = Field(description="읽기 전용 토큰. 서버를 다시 시작하면 바뀐다")
    path: str = Field(description="낭독 페이지 경로 /read/{token}")
    url: str = Field(
        description="시청자에게 알릴 주소. 같은 네트워크에서 열 수 있게 이 PC 의 LAN IP 를 쓴다"
    )
