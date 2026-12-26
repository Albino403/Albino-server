# 실제 스크린샷 (OCR 재측정용, #7)

실제 게임·영상 화면으로 OCR 정확도와 처리 시간을 잰다.
**이미지 파일은 저작권 때문에 저장소에 올리지 않는다** (`.gitignore`). 팀 드라이브 등으로 따로 공유하고,
이 폴더에 받아 두면 된다. 저장소에는 `labels.json` (정답)만 커밋한다.

## 공개 자료로 받기 (지금 들어 있는 13장)

```bash
uv run python scripts/fetch_real_screenshots.py
```

위키미디어 공용의 오픈소스 게임 화면(CC BY-SA, CC0, GPL 등)을 받고, 오픈 무비(Sintel, Tears of Steel, CC BY)·게임 화면
위에 자막·대화창을 그려 넣는다. 출처·라이선스는 스크립트의 `SOURCES` 와 `labels.json` 의 `source` 에 있다.
자막·대화창은 글자를 합성해서 실제 게임보다 쉽다.

## 직접 모으는 법 (시연 게임이 정해지면)

- 종류별로 골고루: 메뉴, 간판·UI 글자, 대화창, 영상 자막. 종류마다 3장 이상.
- 실제로 쓸 해상도 그대로 캡처한다 (예: 1920×1080 전체 화면, 창 모드면 창 크기).
- 어려운 경우도 넣는다: 배경이 복잡한 글자, 작은 글자, 외곽선·그림자 글꼴, 반투명 자막.
- 파일 이름: `<종류>_<번호>.png` (예: `dialog_01.png`). PNG 또는 JPEG.
- 개인 정보(닉네임, 채팅, 계정)가 보이면 찍지 않거나 가린다.

## labels.json

화면에 보이는 **영어 문장을 줄 단위로** 적는다. 위치(bbox)는 적지 않아도 된다 (문장 내용으로 맞춘다).

```json
{
  "dialog_01.png": {
    "kind": "dialog",
    "source": "출처 메모 (게임·영상 이름, 장면)",
    "texts": ["Elder Maren", "The bridge collapsed last night."],
    "region": [60, 700, 1860, 1040]
  }
}
```

| 필드 | 필수 | 설명 |
| --- | --- | --- |
| `kind` | O | `menu` · `sign` · `dialog` · `subtitle` · `other` |
| `source` | - | 출처 메모 |
| `texts` | O | 화면의 영어 문장, 한 줄에 하나. OCR 이 한 줄로 묶는 단위(같은 줄의 단어들)로 적는다 |
| `region` | - | 영역 캡처 측정용 `[x0, y0, x1, y1]`. 대화창·자막 부분만 잘라 측정한다 |

## 측정

```bash
uv sync --group ocr
uv run --group ocr python scripts/ocr_real_benchmark.py          # 전체 화면 + 축소(640) + 영역
uv run --group ocr python scripts/ocr_real_benchmark.py --dump   # 이미지별 오인식 사례 출력
uv run --group ocr python scripts/ocr_real_benchmark.py --mkldnn both  # x86(Windows) PC 에서 잴 때만: oneDNN 끔·켬 비교 (#71)
```

결과 표는 `docs/ocr-poc.md` 의 "실제 스크린샷" 절에 붙인다. 측정은 시연 서버인 Mac 에서 한다 (#81). 서버를 Windows 로 옮길 때의 절차는 [`docs/windows-measurement.md`](../../../docs/windows-measurement.md).
