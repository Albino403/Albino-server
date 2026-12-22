# 시청자용 낭독 페이지 (#52)

시각장애인 시청자가 주소 하나를 열어 두면, 방송 화면 글자와 게임 대사의 번역문을
**화면낭독기(NVDA, VoiceOver 등)가 자동으로 읽어 준다**. 버튼을 켜면 브라우저가 소리 내어 읽는다(TTS).
방송 소리에 TTS 를 섞지 않고 필요한 사람만 따로 듣는다.

```txt
앱 ──(sessionId)──▶ /stream, /audio-stream ──▶ 자막 모음 ──┬─▶ /overlay/<sessionId>  (스트리머 OBS, 이 PC)
                                                         └─▶ /read/<token>          (시청자, 다른 기기)
```

읽는 내용은 자막 웹 주소(#51, [overlay.md](overlay.md))와 같다: 화면에 새로 나타난 문장의 번역과
확정된 음성 대사의 번역.

## 켜기 (기본 꺼짐)

이번 범위 밖 선택 기능이라 기본으로 꺼져 있다 (#66). 꺼져 있으면 낭독 주소 발급(`/read-url`),
낭독 페이지(`/read/{token}`), 낭독 이벤트가 모두 `404 NOT_FOUND` 다. 쓰려면 `.env` 에:

```bash
ENABLE_READ_PAGE=true
```

## 스트리머: 주소 알리기

1. 앱이 번역을 시작하면 낭독 주소를 받는다 (이 PC 에서만 받을 수 있다):
   ```bash
   curl http://localhost:8000/api/v1/subtitles/<sessionId>/read-url
   # {"token": "mivu1mrngCMh2tqkZurzgA", "path": "/read/mivu1mrngCMh2tqkZurzgA",
   #  "url": "http://192.168.1.7:8000/read/mivu1mrngCMh2tqkZurzgA"}
   ```
2. `url` 을 방송 공지·채팅·방송 설명에 올린다. 예:
   "시각장애인 시청자분들은 이 주소를 열면 화면 글자와 대사 번역을 화면낭독기로 들을 수 있습니다: <주소>"
3. 주소는 서버를 다시 시작하면 바뀐다. 그때는 다시 받아서 알린다.

`sessionId` 대신 **읽기 전용 토큰**을 쓴다. 토큰은 서버가 시작할 때 만든 비밀값으로 `sessionId` 를
계산(HMAC)한 값이라, 토큰으로 `sessionId` 를 알아내거나 번역 요청을 보낼 수 없다.

## 시청자가 접속하는 방법

| 방법 | 범위 | 할 일 |
| --- | --- | --- |
| **같은 와이파이 (시연 기본)** | 같은 네트워크의 휴대폰·노트북 | 시연 서버(`scripts/serve.py`)를 켜면 된다. 방화벽에서 8000 포트 허용 |
| Cloudflare Tunnel | 인터넷 어디서나 | 아래 참고. 임시 주소이고 번역 API 도 같이 공개되는 점에 주의 |
| 중계 서버 (미정) | 인터넷 | 번역문만 클라우드에 올리는 구조. 배포·비용 결정 필요 (#10) |

### Cloudflare Tunnel (인터넷 공개, 선택)

```bash
# 설치: macOS `brew install cloudflared` / Windows `winget install Cloudflare.cloudflared`
cloudflared tunnel --url http://localhost:8000
# 출력된 https://<임의 이름>.trycloudflare.com 뒤에 /read/<token> 을 붙여 알린다
```

- 터널을 거친 요청은 프록시 헤더가 붙어 **다른 PC 요청으로 본다**. 그래서 자막 오버레이(`/overlay`)와
  낭독 주소 발급(`read-url`)은 터널로 열리지 않는다(403).
- 하지만 `/api/v1` 의 번역 API(`/screen-translations` 등)는 터널 주소로 누구나 부를 수 있다.
  실제 번역 키(DeepL·OpenAI)를 쓰는 중이면 비용이 나갈 수 있으니, 방송이 끝나면 터널을 끈다.
  IP 당 요청 제한(분당 120회)은 그대로 적용된다.
- 터널 주소는 실행할 때마다 바뀐다.

## 페이지 기능 (접근성)

- **자동 낭독**: 새 문장이 "새 문장" 영역(`role="log"`, `aria-live="polite"`)에 추가되면 화면낭독기가 읽는다.
  읽는 중인 문장을 끊지 않는다. 문장 앞에 "화면:" 또는 "대사:" 를 붙여 구분한다.
- **소리로 읽기**: 화면낭독기가 없을 때 쓰는 브라우저 TTS(Web Speech API).
  브라우저 정책상 사용자가 버튼을 한 번 눌러야 켜진다. 문장이 밀리면 지난 것은 건너뛰고 최신 문장을 읽는다.
  화면낭독기와 같이 켜면 두 번 들리므로, 화면낭독기 사용자는 켜지 않아도 된다(페이지에 안내).
- **설정**: 읽는 속도(느리게~아주 빠르게), 화면 글자 읽기·대사 읽기 선택, 영어 원문도 함께 읽기.
- **지난 문장**: 최근 문장이 위에 오는 목록(최대 50개). 문장마다 "다시 듣기" 버튼.
  페이지를 늦게 열면 그 전 문장(최근 20개)은 목록에만 넣고 자동으로 읽지 않는다.
- **번역 종료**: 스트리머가 번역을 멈추면(`event: clear`) 새 문장 영역을 비운다. 지난 문장 목록은 남긴다.
- **연결 상태**: `role="status"` 로 연결됨 / 다시 연결 중 / 연결할 수 없음을 알린다.
  방송 전이거나 주소가 바뀌었으면 10초마다 다시 시도한다. 다시 연결해도 같은 문장을 두 번 읽지 않는다.
- `lang="ko"`, 원문은 `lang="en"` 으로 표시해 화면낭독기가 영어 발음으로 읽는다.
- 검은 바탕·흰 글자 고대비, 큰 글자, 굵은 노란 포커스 테두리. 모든 조작은 기본 버튼·선택 상자라 키보드만으로 된다.
- 순수 텍스트만 넣는다 (`textContent`). 이모지·장식 문자·HTML 없음. 외부 글꼴·스크립트를 불러오지 않는다.

## 제한

- 세션당 동시 접속 수: `READ_MAX_VIEWERS` (기본 100). 넘으면 `429 TOO_MANY_VIEWERS`.
- 같은 와이파이의 시청자는 공유기 뒤에서 IP 가 같을 수 있어서, 낭독 페이지에는 IP 당 요청 제한을 걸지 않는다.
- 틀린 토큰이거나 세션이 없으면(방송 전, 서버 재시작, 10분 넘게 쓰지 않음) `404 NOT_FOUND`.
- 번역문은 서버 메모리에만 있다. 이미지·오디오는 시청자에게 가지 않는다 (NFR-06).

## API

| 메서드 | 경로 | 누가 | 설명 |
| --- | --- | --- | --- |
| GET | `/api/v1/subtitles/{sessionId}/read-url` | 스트리머 앱 (이 PC) | 낭독 주소 `{token, path, url}` |
| GET | `/read/{token}` | 시청자 | 낭독 페이지 HTML |
| GET | `/api/v1/read/{token}/events` | 낭독 페이지 | SSE. 먼저 `event: history` (최근 자막 배열) 한 번, 이후 `event: subtitle` |

## 확인 방법

```bash
MOCK_MODE=true uv run uvicorn app.main:app --host 0.0.0.0
curl http://localhost:8000/api/v1/subtitles/demo/read-url        # url 을 휴대폰으로 연다
curl -F image=@tests/images/dialog_1.png -F frameId=f1 -F targetLanguage=ko -F sessionId=demo \
  http://localhost:8000/api/v1/screen-translations                # 페이지에 새 문장이 나온다
```

### 화면낭독기 수동 점검 (시연 전)

- [ ] NVDA(Windows) + Chrome/Edge: 페이지를 열어 둔 채 다른 창으로 가도 새 문장을 읽는다
- [ ] VoiceOver(macOS·iPhone) + Safari: 새 문장을 읽는다
- [ ] Tab 만으로 소리로 읽기 → 속도 → 체크 상자 → 다시 듣기 순서로 이동하고, Space/Enter 로 조작된다
- [ ] 소리로 읽기를 켜면 한국어 목소리로 읽고, 원문 함께 읽기를 켜면 영어 목소리로 원문을 읽는다
- [ ] 서버를 껐다 켜면 "다시 연결하는 중" → "연결할 수 없습니다" 를 알린다
