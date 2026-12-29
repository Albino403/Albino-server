# 학교 서버 배포 (#92)

학교 서버(Ubuntu)에 서버를 올려 늘 켜 두는 절차다. 노트북에서 손으로 켜는 방식은 [`deploy.md`](deploy.md).

| 항목 | 값 |
| --- | --- |
| OS | Ubuntu 22.04.5 LTS |
| CPU | Intel Xeon Gold 5218R 2.10GHz, 2 vCPU (x86) |
| 메모리·디스크 | 4 GB · 20 GB |
| 접속 | SSH (학교 서비스가 알려 준 주소·포트), 계정 `ubuntu` |
| 실행 방식 | systemd 서비스 `albino-server` → `deploy_watch.py` → `serve.py` |

- **SSH 비밀번호, DeepL 키, `APP_TOKEN` 값은 채팅·문서·커밋에 올리지 않는다.**
- 외부에서 접속할 수 있는 서버라 `APP_TOKEN` 을 꼭 설정한다 (#91). 비어 있으면 주소를 아는 누구나 OCR·번역을 쓸 수 있다.

## 1. 설치 (처음 한 번)

SSH 로 접속한 뒤 **한 줄씩** 실행한다 (여러 줄을 한 번에 붙여 넣으면 `nano` 같은 대화형 명령이 입력을 받지 못한다):

```bash
sudo apt update
sudo apt install -y git curl libgl1 libglib2.0-0 libgomp1
# libgl1·libglib2.0: OpenCV(PaddleOCR), libgomp1: PaddlePaddle(OpenMP). 없으면 ImportError: libgomp.so.1 (#95)
curl -LsSf https://astral.sh/uv/install.sh | sh        # uv (~/.local/bin/uv)
source ~/.bashrc

git clone https://github.com/Albino403/Albino-server.git ~/Albino-server
cd ~/Albino-server
uv sync --locked --group ocr                           # Python 3.11 도 uv 가 받는다
uv run python scripts/prefetch_models.py               # OCR 모델 미리 받기
```

## 2. 설정 `.env`

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(32))"   # APP_TOKEN 으로 쓸 값. 출력을 채팅·문서에 붙여 넣지 않는다
nano .env
```

| 키 | 값 | 설명 |
| --- | --- | --- |
| `MOCK_MODE` | `false` | Flutter 연동 테스트용으로만 쓸 거면 `true` (OCR·번역 안 함, CPU 거의 안 씀) |
| `APP_TOKEN` | 위에서 만든 값 | 앱은 같은 값을 `X-App-Token` 헤더로 보낸다 (#91) |
| `TRANSLATOR_PROVIDER` | `deepl` | 키가 없으면 `mock` |
| `DEEPL_API_KEY` | 담당자가 직접 입력 | 무료 키는 끝이 `:fx` |
| `OCR_ENABLE_MKLDNN` | `false` (기본값) | x86 CPU 에서 켜면 추론이 실패할 수 있다 (#71) |
| `OCR_KOREAN_REC_MODEL` | `korean_PP-OCRv5_mobile_rec` (기본값) | 번역 언어가 일본어일 때 한글을 읽는 모델 (#139). 메모리가 모자라면 비워서 끈다 (Mac 에서 약 10MB 더 씀) |
| `OCR_MAX_SIDE` | `1280` (기본값) | 2 vCPU 에서 3초를 넘으면 `640` 으로 줄인다 (작은 메뉴 글자는 놓침, #7, #110) |
| `OCR_REC_BATCH_SIZE` | `1` (기본값) | x86 에서는 아직 재지 않았다. `ocr_load_check.py --compare-batch` 로 6 과 비교해 빠른 쪽을 둔다 (#106) |
| `OVERLAY_ALLOW_REMOTE` | `false` (기본값) | 자막 주소를 외부에 열지 않는다 |
| `ENABLE_METRICS` | `false` (기본값) | 모니터링은 노트북에서만 |

`.env` 는 git 에 올라가지 않는다. 권한을 본인만 읽게 한다: `chmod 600 .env`

## 3. 서비스 등록

```bash
sudo cp deploy/albino-server.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now albino-server     # 지금 켜고, 재부팅 때도 켠다
```

| 할 일 | 명령 |
| --- | --- |
| 상태 | `systemctl status albino-server` |
| 로그 보기 | `journalctl -u albino-server -f` |
| 다시 시작 (`.env` 를 고친 뒤) | `sudo systemctl restart albino-server` |
| 끄기 | `sudo systemctl stop albino-server` |
| 확인 | `curl -s localhost:8000/api/v1/health` |

- 계정이나 폴더가 다르면 서비스 파일의 `/home/ubuntu` 를 고친 뒤 다시 복사한다.
- 메모리 상한은 3 GB (`MemoryMax`). 넘으면 서비스가 다시 시작된다.

## 4. 업데이트 (자동)

서비스는 `deploy_watch.py` 로 돈다. main 에 머지되고 CI 가 통과하면 1분 안에 새 코드로 다시 뜬다 (#76, [`deploy.md`](deploy.md) "자동 배포").

- 시연 중에는 멈춘다: `touch ~/Albino-server/.deploy-pause` (지우면 다시)
- 서버의 저장소는 main 브랜치, 커밋 안 된 변경 없음 상태로 둔다

## 5. 외부 접속과 프록시

- 서버는 8000 번 포트로 듣는다. 앱이 접속할 주소(도메인·포트)는 학교 서비스에서 받는다.
- 학교 프록시를 거쳐 들어오면 모든 요청이 프록시 IP 로 보여 요청 제한(IP 당 분당 120회)이 한데 묶인다.
  `journalctl -u albino-server` 의 요청 로그에 찍힌 IP 가 늘 같다면 그 IP 가 프록시다.
  서비스 파일의 `FORWARDED_ALLOW_IPS` 에 그 IP 를 넣고 `sudo systemctl daemon-reload && sudo systemctl restart albino-server`.
- 아무 IP 나 믿게(`*`) 하지 않는다. 누구나 `X-Forwarded-For` 를 속여 요청 제한을 피할 수 있다.

## 6. 속도 확인

2 vCPU x86 이라 OCR 이 Mac(640px 0.29초)보다 느리다. x86 8코어 컨테이너에서 1.33초였다 ([`ocr-poc.md`](ocr-poc.md)).
3초 목표(NFR-01)를 지키는지 서버에서 직접 잰다.

```bash
cd ~/Albino-server
uv run --group ocr python scripts/ocr_benchmark.py --models v6_small --sizes full,half
export APP_TOKEN=$(grep '^APP_TOKEN=' .env | cut -d= -f2-)   # 값을 직접 치지 않아 명령 기록에 안 남는다
uv run python scripts/demo_check.py --url http://localhost:8000
```

앱 PC 에서 실제 경로(학교 프록시 포함)로 재려면:

```bash
read -s APP_TOKEN && export APP_TOKEN                         # 값을 붙여 넣고 Enter (화면·기록에 안 남음)
uv run python scripts/latency_probe.py --url https://<학교 서버 주소> --format jpeg --interval 1 --runs 10
```

결과는 아래 표에 채운다.

| 측정 | 중앙값 | p90 | 3초 초과 |
| --- | --- | --- | --- |
| OCR 1280px (서버 안, 기본값) | TODO | TODO | - |
| OCR 640px (서버 안) | TODO | TODO | - |
| 앱 PC → 학교 서버 왕복 (`latency_probe`) | TODO | TODO | TODO |

느리면 이 순서로 바꿔 본다: 앱이 JPEG 로 보내기 → 대화창 영역만 잘라 보내기(응답 bbox 에 잘라낸 위치를 더함) →
그래도 3초를 넘으면 시연은 Mac 노트북([`deploy.md`](deploy.md))으로 하고 학교 서버는 mock 연동용으로 쓴다.
