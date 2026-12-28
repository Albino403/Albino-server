# 시연 서버 실행 절차 (Mac 노트북, 로컬)

시연 서버는 **발표용 노트북에서 로컬로** 띄운다 (2026-12-21 결정, #36).
서버 노트북은 **Mac(Apple Silicon)** 이고, 앱은 **Windows PC** 에서 같은 와이파이로 접속한다 (2026-12-23 결정, #81).
OCR 처리 시간은 이 Mac 에서 잰 값(1280×720 → 0.29초, [`ocr-poc.md`](ocr-poc.md))을 기준으로 한다.
클라우드·HTTPS·Docker 는 쓰지 않는다. 비용이 없고, 화면 이미지가 노트북 밖으로 나가지 않으며(NFR-06),
OCR·음성 인식은 인터넷 없이 돈다.
선택 사항인 모니터링(Prometheus·Grafana)만 Docker Compose 로 띄운다 ([`monitoring.md`](monitoring.md), #79).

> 학교 서버(Ubuntu)에 늘 켜 두는 배포는 [`deploy-server.md`](deploy-server.md) (#92).

완료 기준: 이 문서 절차만으로 서버를 띄우고, 앱 PC 에서 `/health` 가 `"status": "ok"` 로 응답한다.

## 한눈에 보기

```bash
uv sync --group ocr --group stt              # 1. 설치 (처음 한 번)
cp .env.example .env                         # 2. 설정 (처음 한 번, 아래 표대로 수정)
uv run python scripts/prefetch_models.py     # 3. 모델 미리 받기 (인터넷 있을 때 한 번)
uv run --group ocr python scripts/ocr_load_check.py  # 3-1. 이 노트북 OCR 속도 점검 (노트북이 바뀌면 꼭, #106)
uv run python scripts/serve.py               # 4. 실행 → 출력된 "앱 PC" 주소를 앱에 입력
                                             #    (main 머지 시 자동 갱신: scripts/deploy_watch.py, 아래 "자동 배포")
uv run python scripts/demo_check.py --url http://<Mac IP>:8000   # 5. 앱 PC 에서 점검
```

## 1. 설치 (처음 한 번)

| | macOS (시연 서버) | Windows (서버를 옮길 때) |
| --- | --- | --- |
| uv | `brew install uv` | `winget install astral-sh.uv` |
| 코드 | `git clone https://github.com/Albino403/Albino-server.git` | 같음 |
| 의존성 | `uv sync --group ocr --group stt` | 같음 |

- `--group ocr` 은 PaddleOCR, `--group stt` 는 음성 자막(Whisper)이다. 음성 자막을 안 쓰면 `stt` 는 빼도 된다.
- `uv sync` 는 지정한 그룹만 남기므로, 나중에 다시 실행할 때도 두 그룹을 함께 적는다.

## 2. 설정 `.env` (처음 한 번)

`cp .env.example .env` (Windows PowerShell 은 `copy .env.example .env`) 후 아래 값만 바꾼다.

| 키 | 시연 값 | 설명 |
| --- | --- | --- |
| `MOCK_MODE` | `false` | true 면 고정 응답 (앱 연동 테스트용) |
| `TRANSLATOR_PROVIDER` | `deepl` 또는 `openai` | 팀 결정 전이면 둘 중 키가 있는 쪽 (#3, #10) |
| `DEEPL_API_KEY` / `OPENAI_API_KEY` | 담당자가 직접 입력 | **채팅·문서·커밋에 붙여 넣지 않는다** |
| `OCR_ENGINE` | `paddleocr` | 기본값 그대로 |
| `OCR_ENABLE_MKLDNN` | `false` | 기본값 그대로. Mac(Apple Silicon)은 oneDNN 을 쓰지 않는다. 서버를 x86(Windows) 으로 옮기면 켜면 실패할 수 있으니 [windows-measurement.md](windows-measurement.md) 로 먼저 확인 (#71) |
| `OCR_MAX_SIDE` | `1280` | 기본값 그대로. 게임 메뉴의 작은 글자까지 읽는다. 자막·대화창만 번역하는데 느리면 `640` (2배 빠름, #7) |
| `OCR_REC_BATCH_SIZE` | `1` | 기본값 그대로. PaddleOCR 기본(6)보다 2배 이상 빠르다. 노트북이 바뀌면 `ocr_load_check.py --compare-batch` 로 확인 (#106) |
| `OCR_PARTIAL` | `true` | 기본값 그대로. 바뀐 영역만 다시 OCR 한다 (#111). 결과가 이상하면 `false` 로 끄고 알려 준다 |
| `STT_ENGINE` | `whisper` | 음성 자막을 안 쓰면 `mock` |

나머지(제한 시간, 요청 제한 120회/분 등)는 기본값 그대로 둔다. `.env` 는 git 에 올라가지 않는다.

## 3. 모델 미리 받기 (인터넷 있을 때 한 번)

```bash
uv run python scripts/prefetch_models.py
```

- PaddleOCR 모델은 `~/.paddlex/official_models`, Whisper 모델은 `~/.cache/huggingface` 에 저장된다.
- 받아 두면 시연장에서는 `serve.py --offline` 으로 인터넷 없이 OCR·음성 인식이 뜬다.
- `.env` 의 모델 이름을 바꿨다면 다시 실행한다.

## 4. 실행

```bash
uv run python scripts/serve.py              # 인터넷 있음
uv run python scripts/serve.py --offline    # 인터넷 없음 (모델을 내려받으려 하지 않음)
uv run python scripts/serve.py --check      # 띄우지 않고 점검만
```

시작하면 먼저 점검 결과와 접속 주소를 보여 준다.

```txt
시연 서버 점검
  ✅ .env: 있음
  ✅ MOCK_MODE: false
  ✅ OCR: PaddleOCR (PP-OCRv6_small_det)
  ✅ 번역: deepl (키 있음, 실제 확인은 서버 시작 때 /health)
  ✅ 음성 인식: Whisper base.en

접속 주소
  이 PC:  http://localhost:8000/api/v1/health
  앱 PC:  http://192.168.0.12:8000  (같은 와이파이, 방화벽 허용 필요)
```

- ❌ 가 있으면 서버를 띄우지 않는다. 표시된 대로 고치고 다시 실행한다.
- 워커는 항상 1개다. 세션·번역 캐시·요청 제한이 프로세스 메모리에 있어서 여러 개면 서로 다른 값을 본다.
- 종료는 `Ctrl+C`. 종료하면 세션·캐시는 모두 사라진다 (이미지·오디오는 원래 저장하지 않는다).

### 자동 배포: main 에 머지되면 서버 갱신 (#76)

`serve.py` 대신 아래를 켜 두면, PR 이 main 에 머지되고 CI 가 통과한 뒤 약 1분 안에 서버가 새 코드로 다시 뜬다.

```bash
uv run python scripts/deploy_watch.py                 # 서버 실행 + 1분마다 main 확인
uv run python scripts/deploy_watch.py --offline       # serve.py --offline 으로
uv run python scripts/deploy_watch.py --groups ocr,stt  # 음성 자막도 쓰면 (uv sync 그룹)
```

| 단계 | 내용 |
| --- | --- |
| 확인 | `--interval`(기본 60초)마다 `git fetch origin main`. 새 커밋이면 GitHub 의 CI(`check (ubuntu-latest)`, `check (windows-latest)`)를 확인. 진행 중이면 다음에 다시, 실패면 배포 안 함 |
| 배포 | 서버 중지 → `git merge --ff-only` → `uv sync --locked --group ocr` → 서버 시작 → `/health` 응답 확인 |
| 실패 | 이전 커밋으로 되돌리고(`git reset --hard <이전>`) 이전 서버를 다시 띄운다. 그 커밋은 다시 시도하지 않는다 |

- **시연 중에는 배포를 멈춘다:** 저장소 폴더에 빈 파일 `.deploy-pause` 를 만들면 배포하지 않는다 (지우면 다시).
  배포하면 서버가 다시 시작되면서 세션·캐시가 사라지고 모델을 다시 읽는다 (수십 초).
  - macOS: `touch .deploy-pause` · Windows PowerShell: `New-Item .deploy-pause`
- 노트북 저장소는 **main 브랜치, 커밋 안 된 변경 없음** 상태로 둔다. 추적 중인 파일을 고쳐 두었거나 다른 브랜치면 배포하지 않는다 (`.env` 는 상관없다).
- 서버를 중지한 뒤 `uv sync` 를 한다. Windows 는 실행 중인 서버가 패키지 파일을 잡고 있기 때문이다.
- 저장소가 공개라 노트북에 GitHub Actions 러너(self-hosted)를 두지 않았다. 러너를 두면 외부 PR 이 노트북에서 코드를 실행할 수 있다.
- GitHub API 는 토큰 없이 시간당 60회까지라 새 커밋이 있을 때만 부른다. 부족하면 환경 변수 `GITHUB_TOKEN`.
- 종료는 `Ctrl+C`. 서버도 함께 꺼진다.

## 5. 앱 PC 에서 연결

서버(Mac)와 앱(Windows PC)이 다른 컴퓨터라 네트워크로 연결한다.

1. 두 PC 를 **같은 와이파이**에 연결한다.
2. Mac 방화벽에서 포트 8000 을 연다.
   - macOS: 서버를 처음 띄울 때 "수신 연결을 허용하시겠습니까" 창이 뜨면 **허용**. 놓쳤다면 시스템 설정 → 네트워크 → 방화벽 → 옵션에서 python 을 "수신 연결 허용"으로 바꾼다.
   - Windows (서버를 Windows 로 옮겼을 때): 처음 실행할 때 뜨는 방화벽 창에서 **개인 네트워크 허용**. 창이 안 떴거나 거부했다면 관리자 PowerShell 에서
     ```powershell
     New-NetFirewallRule -DisplayName "Albino 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
     ```
     와이파이가 "공용 네트워크"로 잡혀 있으면 설정 → 네트워크 → 와이파이 속성에서 "개인 네트워크"로 바꾼다.
3. Windows 앱 PC 브라우저에서 `http://<Mac IP>:8000/api/v1/health` 를 열어 `"status": "ok"` 와 각 `ready: true` 를 확인한다.
4. 앱 설정 > 번역 서버 > **서버 주소** 에 `<Mac IP>:8000` 을 넣고 **주소 저장** 을 누른다 (Albino-client#129, 앱을 다시 켜지 않아도 된다).

Mac IP 는 `serve.py` 가 "앱 PC" 줄에 보여 준다. 직접 볼 때는 `ipconfig getifaddr en0`.
와이파이를 바꾸거나 Mac 이 잠들었다 깨면 IP 가 바뀔 수 있다. `serve.py` 는 실행 중 IP 가 바뀌면 터미널에
`⚠️ 이 PC 의 IP 가 바뀌었다: 192.168.0.116 → 192.168.1.2` 와 앱에 넣을 새 주소를 크게 출력한다 (#133). 그 값을 앱 설정에 넣는다.

### 요청이 들어오는지 보기 (#127)

서버 터미널에 10초마다 요청 요약이 찍힌다 (`ACTIVITY_LOG_SECONDS=10`, 0 이면 끔).
아무도 안 쓰는 동안은 찍지 않고, 끊기거나 다시 오면 한 번씩 알린다.

```txt
INFO:     albino.activity - requests started: 12 in last 10s from 192.168.0.87 (12) | last 0s ago from 192.168.0.87: POST /api/v1/screen-translations 200
INFO:     albino.activity - requests stopped: none in last 10s | last 14s ago from 192.168.0.87: POST /api/v1/screen-translations 200
INFO:     albino.activity - requests resumed: 3 in last 10s from 192.168.0.87 (3) | ...
```

- 앱이 "연결할 수 없음" 인데 터미널에 아무것도 안 찍힘 → 요청이 서버까지 오지 않는다. 앱의 서버 주소(바뀐 IP), 와이파이를 본다
- `requests stopped` 가 찍힘 → 앱이 보내다가 멈췄다. 앱 쪽(캡처 중지, 오류)이나 와이파이 재연결을 본다
- 요청은 오는데 상태 코드가 `504`·`503` → 서버 처리 문제. 그 위의 `ocr`·`translate` 로그를 본다
- IP·경로·상태 코드만 남는다. 이미지·문장·세션 ID 는 남기지 않는다

### Mac 서버 주의

- **잠자기 방지 (#133):** 잠자기에 들어가면 서버가 응답하지 않는다. `serve.py`(자동 배포 `deploy_watch.py` 도 serve.py 를 띄운다)는 macOS 에서 서버가 도는 동안 `caffeinate -ims` 로 잠자기를 막고, 서버가 끝나면 같이 끝난다. 점검 줄 `✅ 잠자기: 서버가 도는 동안 막음` 으로 확인한다. 끄려면 `--allow-sleep`.
  - 그래도 **덮개를 닫으면 잠드니** 열어 둔다.
  - **충전기를 연결한다.** 배터리면 점검에 `⚠️ 전원: 배터리 사용 중` 이 나온다. 2026-12-28 교내 대회에서는 배터리 잠자기 설정이 1분(`pmset -g` 의 `sleep 1`)이라 시연 중 30번 넘게 잠들어 연결이 끊겼다 (`docs/demo-rehearsal.md`).
  - 서버 없이도 설정을 바꿔 두려면: 시스템 설정 → 배터리 → 옵션에서 "디스플레이가 꺼져 있을 때 자동으로 잠자기 방지" 를 켜거나, `sudo pmset -b sleep 0` (배터리일 때 잠자기 안 함, 시연 끝나면 `sudo pmset -b sleep 1` 등으로 되돌린다).
- 저전력 모드를 끈다. OCR 이 느려진다.
- 앱을 같은 Mac 에서 돌리지 않는다 (Flutter 앱의 캡처·오버레이는 Windows 전용).

## 6. 시연 전 점검

```bash
uv run python scripts/demo_check.py --url http://<Mac IP>:8000
```

8개 항목이 모두 ✅ 인지 확인한다. mock 엔진이 섞여 있으면 ⚠️ 가 뜬다. 수동 확인 항목과 리허설 순서는
[`docs/demo-rehearsal.md`](demo-rehearsal.md) 를 따른다.

## 7. 방송 송출 중 지연 확인 (#86)

앱이 유튜브·치지직으로 직접 송출하면(#85) 3초 목표(NFR-01)를 다시 확인한다.

- 서버는 Mac 에서 따로 돌아서 송출 때문에 OCR 이 느려지지는 않는다.
- 앱 PC(Windows)는 게임, 캡처, 영상 인코딩을 함께 돌린다. 와이파이 업로드도 송출(3~6 Mbps)과 프레임 전송이 나눠 쓴다.
- 그래서 **앱 PC 에서** 송출을 켠 상태와 끈 상태의 왕복 지연을 비교한다.

앱의 직접 송출(Albino-client#47)이 아직 없으면 같은 PC 에서 OBS 로 같은 비트레이트를 송출해 부하를 대신한다.
유튜브는 "일부 공개", 치지직은 테스트 방송으로 한다. 스트림 키는 OBS·앱에만 넣고 서버나 문서에 적지 않는다.

앱 PC 에서 (서버 저장소를 받아 `uv sync` 한 뒤):

```powershell
# 1) 송출 끔: 기준값
uv run python scripts/latency_probe.py --url http://<Mac IP>:8000 --format jpeg --interval 1 --runs 20
# 2) 게임 + 송출 켬: 같은 명령을 다시 실행
uv run python scripts/latency_probe.py --url http://<Mac IP>:8000 --format jpeg --interval 1 --runs 20
```

- `--interval 1`: 앱처럼 1초에 한 프레임씩 보낸다. 쉬지 않고 보내면 실제보다 나쁘게 나온다.
- 출력의 "3초 초과 N회, 최대 M ms" 와 표의 "네트워크·기타" 를 아래 표에 옮긴다.
- 이 스크립트는 전송·서버 처리만 잰다. 게임 부하에서 캡처·오버레이가 늦어지는 시간은 앱 쪽에서 따로 잰다.

| 조건 | 송출 설정 | 합계 중앙값 ms | 합계 p90 ms | 최대 ms | 3초 초과 | 네트워크·기타 중앙값 ms |
| --- | --- | --- | --- | --- | --- | --- |
| 송출 끔 | - | TODO | TODO | TODO | TODO | TODO |
| 게임 + 송출 | TODO (예: 1080p30 6000 kbps) | TODO | TODO | TODO | TODO | TODO |

측정 환경(앱 PC CPU·GPU, 와이파이 대역 2.4/5 GHz, 송출 플랫폼)도 함께 적는다.

**3초를 넘으면** 아래 순서로 바꿔 보고 다시 잰다.

1. 송출 비트레이트를 낮춘다 (1080p30 6000 kbps → 720p30 4500 kbps)
2. 5 GHz 와이파이를 쓰고, 공유기 가까이에 둔다. 가능하면 앱 PC 는 유선으로 연결한다
3. 프레임을 JPEG 로 보낸다. 그래도 크면 앱에서 대화창·자막 영역만 잘라 보내고, 응답 bbox 에 잘라낸 위치(x, y)를 더해
   원래 프레임 좌표로 돌린다 (서버에는 영역 파라미터가 없다)
4. 그래도 넘으면 결과를 #86 에 남기고 팀과 정한다

## 인터넷

| 기능 | 인터넷 필요? |
| --- | --- |
| OCR (PaddleOCR) | 아니오 (모델을 미리 받았다면) |
| 음성 인식 (Whisper) | 아니오 (모델을 미리 받았다면) |
| 번역 (DeepL·OpenAI) | **예** — 클라우드 API |

- 시연장 와이파이가 불안하면 **휴대폰 핫스팟**에 Mac 과 앱 PC 를 함께 연결한다.
- 번역기 키는 서버 시작 때 한 번 확인한다. 이때 인터넷이 없으면 로그만 남기고 서버는 뜨며, 인터넷이 붙은 뒤의 요청은 정상 번역된다.
- 같은 문장은 번역 캐시에서 바로 나오므로, 리허설 때 시연 화면을 한 번 돌려 두면 본 시연의 번역 지연이 줄어든다
  (서버를 다시 켜면 캐시가 비워진다).

## 문제 해결

| 증상 | 원인·해결 |
| --- | --- |
| 앱에서 갑자기 요청이 안 옴 | 서버 터미널의 `albino.activity` 줄을 본다 (5번 "요청이 들어오는지 보기"). "IP 가 바뀌었다" 안내가 있으면 새 주소를 앱 설정에 넣는다. Mac 이 잠들었는지는 `pmset -g log \| grep "Entering Sleep"` 로 본다 |
| 앱 PC 에서 접속이 안 됨 (localhost 는 됨) | 방화벽(5-2), 다른 와이파이, 시연장 와이파이의 기기 간 차단(AP 격리) → 핫스팟 사용 |
| `/health` 의 `ocr.ready: false` | `uv sync --group ocr --group stt` 를 안 했거나 모델이 없음 → 3번 다시 |
| `translator.ready: false` | 키가 틀렸거나 한도 초과. `.env` 확인 후 서버 재시작 |
| `stt.ready: false` | 음성 자막만 꺼진 상태. `--offline` 인데 Whisper 모델을 안 받았으면 3번 다시 |
| 첫 요청이 수십 초 걸림 | 모델을 내려받는 중 → 시연 전에 3번을 해 둔다 |
| 응답이 `RATE_LIMITED` (429) | 한 PC 에서 분당 120회 초과. 앱의 캡처 주기를 늘리거나 `.env` 의 `RATE_LIMIT_PER_MINUTE` 를 올린다 (0 = 끔) |
| `Address already in use` | 이미 서버가 떠 있음 → 기존 창을 닫거나 `--port 8001` |
| 결과가 계속 "Welcome, adventurer!" | `MOCK_MODE=true` 상태 → `.env` 를 고치고 재시작 |

## 범위 밖 (결정에 따라 하지 않은 것)

- HTTPS: 같은 네트워크 안에서 앱과 서버가 직접 통신하므로 쓰지 않는다. 클라우드로 옮기면 리버스 프록시(Caddy 등)로 붙인다.
- 클라우드 배포·Docker, 프록시 뒤 실제 IP(`X-Forwarded-For`) 처리, 접근 제한. 자동 배포(CD)는 노트북이 main 을 감시하는 방식으로 대신한다 (위 "자동 배포").
  클라우드로 옮기기로 하면 별도 이슈로 진행한다. 요청 제한이 클라이언트 IP 기준이라 프록시 뒤에서는 IP 처리가 꼭 필요하다.
