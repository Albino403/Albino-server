# 자막 웹 주소 (#51)

번역 자막을 브라우저 주소 하나로 띄운다. OBS 같은 방송 프로그램에 "브라우저 소스"로 올리거나
브라우저 창으로 열어 두면, 앱이 보내는 화면·음성의 번역이 실시간으로 나타난다.

> 앱이 유튜브·치지직으로 직접 송출하면 자막도 앱이 송출 영상에 합성한다 (#85, Albino-client#46).
> 이 자막 주소는 OBS 로 방송할 때의 대안으로 유지한다.

```txt
앱 ──(sessionId)──▶ /stream (화면)  ─┐
앱 ──(sessionId)──▶ /audio-stream (소리) ─┤──▶ 자막 모음 ──(SSE)──▶ /overlay/<sessionId>
                                       │      (메모리)             (OBS 브라우저 소스)
POST /screen-translations (sessionId) ─┘
```

## 무엇이 자막으로 나오나

| 출처 | 나오는 것 | 안 나오는 것 |
| --- | --- | --- |
| 화면 번역 (`/stream`, `/screen-translations`) | 새로 나타난 문장(`changed: true`)의 번역 | 같은 화면이 계속 보일 때(반복하지 않음), 번역 실패한 문장 |
| 음성 자막 (`/audio-stream`, 선택 기능) | 확정된 문장(`final`). 번역이 실패하면 원문 | 말하는 중 미리보기(`partial`) |

음성 자막은 이번 범위 밖이라 서버 기본값에서 꺼져 있다 (`ENABLE_AUDIO_STREAM=true` 로 켬, #66).
기본 상태에서는 화면 번역 자막만 나온다.

`sessionId` 를 보낸 요청만 나온다. 앱은 실행할 때 무작위 ID(UUID 등)를 하나 만들어
`/stream` (음성 자막을 켰다면 `/audio-stream` 에도) **같은 값**을 보내고, 자막 주소를 사용자에게 보여 준다.
세션 ID 는 영문·숫자·`-`·`_`·`.` 만, 128자까지 쓴다.

## 사용법

1. 서버 실행: `uv run python scripts/serve.py` (시작할 때 자막 주소를 알려 준다)
2. 앱에서 번역을 시작한다 (`sessionId` 포함).
3. 주소를 연다: `http://localhost:8000/overlay/<세션ID>`

### OBS 브라우저 소스

1. 소스 목록 `+` → **브라우저**
2. URL: `http://localhost:8000/overlay/<세션ID>?size=48`
3. 너비·높이: 방송 해상도와 같게 (예: 1920 × 1080)
4. "사용자 지정 CSS" 는 비워 둔다 (배경은 이미 투명)
5. 화면 위치·크기는 OBS 에서 소스를 끌어 맞춘다

## 옵션 (주소 뒤 `?이름=값&...`)

| 이름 | 값 | 기본 | 설명 |
| --- | --- | --- | --- |
| `size` | 12~120 | 40 | 글자 크기(px) |
| `color` | CSS 색 (`yellow`, `%23ffcc00`) | `#ffffff` | 글자 색. `#` 은 `%23` 으로 |
| `pos` | `top` · `bottom` | `bottom` | 자막 위치 |
| `duration` | 1~60 | 6 | 한 줄이 보이는 시간(초) |
| `lines` | 1~10 | 2 | 동시에 보이는 최대 줄 수 (넘으면 오래된 줄부터 지움) |
| `original` | `1` | 끔 | 번역 아래에 원문을 작게 |
| `bg` | `0` | 켬 | `0` 이면 반투명 배경 상자 없이 외곽선만 |
| `kind` | `screen` · `speech` | 모두 | 화면 문장만 / 음성 자막만 |

예: `http://localhost:8000/overlay/abc123?size=52&color=yellow&pos=top&original=1`

## 접근 제한

- 기본은 **이 PC 에서만** 열린다 (`localhost`, `127.0.0.1`). 다른 PC 에서 열면 `403 FORBIDDEN`.
  자막에는 화면·대화 내용이 들어가므로, 같은 와이파이의 다른 사람이 세션 ID 만 알면 볼 수 있게 두지 않는다.
- 다른 PC(예: 방송용 PC)에서 열어야 하면 `.env` 에 `OVERLAY_ALLOW_REMOTE=true`.
  이때는 세션 ID 를 추측하기 어려운 값(UUID)으로 쓴다.
- 터널·프록시(cloudflared 등)를 거친 요청은 프록시 헤더(`X-Forwarded-For`, `Forwarded`, `CF-Connecting-IP`,
  `X-Real-IP`)가 붙어 있으면 다른 PC 요청으로 보고 막는다. 시청자용 낭독 페이지([read-page.md](read-page.md))는 선택 기능이라 기본으로 꺼져 있다 (`ENABLE_READ_PAGE=true`, #66).

## 동작 방식

- `GET /overlay/{sessionId}`: 자막 화면 HTML. 외부 글꼴·스크립트를 불러오지 않아 인터넷 없이도 된다.
  글자는 `textContent` 로만 넣어 HTML 로 해석되지 않는다.
- `GET /api/v1/subtitles/{sessionId}/events`: Server-Sent Events.
  ```txt
  event: subtitle
  id: 7
  data: {"id": 7, "kind": "speech", "text": "Run!", "translated": "뛰어!"}
  ```
  연결한 뒤에 나온 자막만 보낸다. 15초마다 `: ping` 주석 줄로 연결을 유지한다.
  끊기면 브라우저(EventSource)가 스스로 다시 연결한다.
- **번역이 끝나면 자막을 지운다** (#61): 화면 스트림(`/stream`)이 `stop` 이나 연결 끊김으로 끝날 때,
  `DELETE /api/v1/sessions/{sessionId}` 를 부를 때 `event: clear` 를 보내고 페이지는 자막을 바로 지운다.
  REST(`/screen-translations`)만 쓰는 앱은 번역을 멈출 때 세션 삭제를 부른다.
- 자막은 서버 메모리에만 있고(세션별 최근 20개), 보는 페이지가 없고 `SESSION_TTL_SECONDS` 동안
  쓰지 않은 세션은 지운다. 이미지·오디오는 자막 모음에 들어가지 않는다.
- 페이지가 자막을 받지 못하고 50개 넘게 밀리면 오래된 것부터 버린다.

## 확인 방법

```bash
MOCK_MODE=true uv run uvicorn app.main:app
# 브라우저: http://localhost:8000/overlay/demo?color=yellow&original=1
# 다른 터미널에서 화면 번역 요청을 보내면 자막이 뜬다
curl -F image=@tests/images/dialog_1.png -F frameId=f1 -F targetLanguage=ko -F sessionId=demo \
  http://localhost:8000/api/v1/screen-translations
# 이벤트만 보기
curl -N http://localhost:8000/api/v1/subtitles/demo/events
```
