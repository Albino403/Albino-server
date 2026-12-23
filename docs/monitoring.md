# 모니터링 (Prometheus + Grafana)

서버의 지연, 처리량, 캐시 적중률, 오류를 대시보드로 봅니다 (#79).
시연 리허설이나 Windows 노트북 측정(`docs/windows-measurement.md`) 때 켜 두면 NFR-01(3초, OCR 1초)을 바로 확인할 수 있습니다.

```txt
서버 (노트북에서 직접 실행, :8000)          Docker
  /metrics  ◀── 5초마다 수집 ──  Prometheus (127.0.0.1:9090)
                                    ▲
                                 Grafana (127.0.0.1:3000) "알비노 서버" 대시보드
```

- **Docker 는 모니터링에만 씁니다.** 서버는 지금처럼 `scripts/serve.py` 로 직접 실행합니다 (#10, 2026-12-23 결정).
- 모니터링을 안 켜도 서버는 그대로 동작합니다. 시연에 꼭 필요한 것은 아닙니다.
- 메트릭에는 숫자(요청 수, 처리 시간, 개수)만 들어갑니다. 이미지·문장·세션 ID 는 넣지 않습니다 (NFR-06).

## 실행

준비: [Docker Desktop](https://www.docker.com/products/docker-desktop/) 설치 후 실행 (Windows·macOS).

```bash
# 1) 서버: .env 에 ENABLE_METRICS=true 를 넣고 실행
uv run python scripts/serve.py

# 2) 모니터링 (저장소 루트에서)
docker compose -f monitoring/docker-compose.yml up -d

# 3) 확인
curl http://localhost:8000/metrics        # 서버 메트릭 (Windows PowerShell 은 curl.exe)
# 브라우저: http://localhost:3000  → "알비노 서버" 대시보드 (로그인 없이 보기, 편집은 admin / admin)
# 수집 상태: http://localhost:9090/targets  → albino 가 UP 이어야 한다

# 끄기 (측정 기록은 볼륨에 남는다. 지우려면 down -v)
docker compose -f monitoring/docker-compose.yml down
```

`/metrics` 가 꺼져 있으면(`ENABLE_METRICS=false`, 기본값) 404 이고 대시보드의 "서버" 칸이 `꺼짐` 으로 나옵니다.
서버 포트를 8000 이 아닌 값으로 띄웠다면 `monitoring/prometheus/prometheus.yml` 의 `targets` 도 바꿉니다.

## 접근 범위

| 대상 | 접근 |
| --- | --- |
| `/metrics` | `ENABLE_METRICS=true` 일 때만. 이 PC·사설 네트워크(공유기 내부망, Docker 네트워크)에서만 열리고 공인 IP 나 터널·프록시를 거친 요청은 403 |
| Prometheus `:9090`, Grafana `:3000` | 이 PC(127.0.0.1)에만 열린다. 다른 PC 에서는 접속할 수 없다 |

Docker 안의 Prometheus 는 루프백이 아니라 Docker 네트워크 주소로 들어올 수 있어서, `/metrics` 는 자막 주소(이 PC 만)보다 조금 넓게 사설 주소까지 허용합니다.
같은 와이파이의 다른 기기도 `/metrics` 숫자를 볼 수 있다는 뜻이니, 공용 와이파이에서는 꺼 두는 편이 좋습니다.

## 대시보드

| 줄 | 패널 | 보는 법 |
| --- | --- | --- |
| 상태 | 서버, 엔진 준비, WebSocket 연결, 세션, 번역 캐시 문장 | 서버 `꺼짐` = 수집 실패. 엔진 `사용 불가` = `/health` 의 `ready: false` |
| 지연 | 화면 번역 서버 처리 시간 p50/p95 | 빨간 점선 3초 (NFR-01). 전송·오버레이 시간은 빠져 있으니 실제로는 이보다 조금 길다 |
| | OCR 시간 p50/p95 | 빨간 점선 1초. OCR 을 생략한 프레임은 빠진다 |
| | 번역 시간 p50/p95 | 빨간 점선 1.5초 (`TRANSLATION_DEADLINE_SECONDS`) |
| | 엔드포인트별 응답 시간 p95 | 경로 템플릿별 (`/overlay/{session_id}` 처럼 ID 는 묶인다) |
| 처리량·캐시 | 요청 수, 프레임 수 (OCR 생략 여부) | 같은 화면이 이어지면 OCR 생략이 늘어야 정상 (OCR-05) |
| | 번역 캐시 적중률, OCR 생략 비율 | 보고 있는 시간 범위 전체 기준 |
| | 번역 결과 | `cached` 캐시, `translated` 번역기 호출, `failed` 실패 |
| 오류 | HTTP 오류 응답 | 429 요청 제한, 5xx 서버·엔진 오류 |
| | 번역 실패 문장 | 화면 번역은 실패해도 200 이고 문장별 `error` 로 온다 (#64). `TIMEOUT`·`PROVIDER_UNAVAILABLE` |

대시보드 원본은 `monitoring/grafana/dashboards/albino.json` 입니다. Grafana 화면에서 고친 내용은 저장되지 않으니(파일로 불러온 대시보드),
바꾸려면 화면에서 고친 뒤 JSON 을 내보내 이 파일에 덮어쓰고 PR 로 올립니다.
`tests/test_monitoring_config.py` 가 대시보드 쿼리에 서버에 없는 메트릭 이름이 있는지 검사합니다.

## 메트릭 목록

| 이름 | 종류 | 라벨 | 내용 |
| --- | --- | --- | --- |
| `albino_http_requests_total` | counter | method, route, status | HTTP 요청 수. 없는 경로는 route=`unmatched` |
| `albino_http_request_duration_seconds` | histogram | method, route | 응답 헤더를 보낼 때까지 걸린 시간 |
| `albino_frames_total` | counter | skipped | 처리한 프레임 (`/ocr`, `/screen-translations`, WS `/stream`) |
| `albino_ocr_duration_seconds` | histogram | | 프레임당 OCR 시간 (생략 프레임 제외) |
| `albino_translate_duration_seconds` | histogram | | 요청당 번역 시간 |
| `albino_screen_duration_seconds` | histogram | | 화면 번역 한 프레임 서버 처리 시간 (응답의 `timings.totalMs`) |
| `albino_translations_total` | counter | result | 번역 문장 수 (cached / translated / failed) |
| `albino_translation_errors_total` | counter | code | 번역 실패 문장 수 (오류 코드별) |
| `albino_websocket_connections` | gauge | path | 열린 WebSocket 수 |
| `albino_engine_ready` | gauge | component, name | OCR·번역기 준비 상태 (1/0) |
| `albino_translation_cache_entries` | gauge | | 번역 캐시 문장 수 |
| `albino_sessions` | gauge | | 메모리의 세션 수 |

`/translations` 에서 문장이 전부 실패해 503·504 가 나면 번역 실패 문장 수에는 들어가지 않고 HTTP 오류 응답으로만 셉니다.

## 확인한 환경

| 항목 | 값 |
| --- | --- |
| OS | macOS (Apple Silicon), Docker Desktop 29.8 / Compose v5.5 |
| 이미지 | `prom/prometheus:v3.5.0`, `grafana/grafana:12.1.0` |
| 확인 | Mock 서버에 화면 번역 20회 → Prometheus 수집 `up`, 대시보드 20개 패널 쿼리 모두 오류 없음 |

Windows 노트북에서는 아직 확인하지 않았습니다. Windows Docker Desktop 도 `host.docker.internal` 을 지원하므로 같은 명령으로 동작할 것으로 봅니다.

## 문제 해결

| 증상 | 확인 |
| --- | --- |
| 대시보드 "서버" 가 `꺼짐` | 서버가 켜져 있는지, `.env` 에 `ENABLE_METRICS=true` 인지, http://localhost:9090/targets 의 오류 메시지 |
| targets 에 `403` | 서버가 프록시 헤더를 받았거나 공인 IP 로 보인 경우. 서버 로그의 `GET /metrics` 줄에서 접속 주소 확인 |
| targets 에 `connection refused` | 서버 포트가 8000 이 아니거나, `--host 127.0.0.1` 로 띄워 Docker 에서 닿지 않을 수 있음 → `serve.py` 기본(`0.0.0.0`)으로 실행 |
| 그래프가 비어 있음 | 요청이 아직 없으면 정상. `scripts/latency_probe.py` 나 앱으로 요청을 보낸다 |
| `docker compose` 가 없음 | Docker Desktop 이 꺼져 있다. 실행 후 다시 |
