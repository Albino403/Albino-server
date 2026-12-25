# Windows 노트북 측정 절차 (#7)

> **지금은 쓰지 않는다 (2026-12-23).** 시연 서버를 Mac(Apple Silicon)에서 돌리기로 해서 Windows 측정은 #7 에서 뺐다 (#81).
> 서버를 Windows 노트북으로 옮기게 되면 그때 이 절차를 따른다. 실제 스크린샷 인식률은 Mac 에서 잰다 ([`ocr-poc.md`](ocr-poc.md) "실제 스크린샷 재측정").

발표용 Windows 노트북(x86 CPU)에서 OCR 속도·정확도와 서버 왕복 지연을 재는 절차다.
지금까지 측정은 Apple Silicon Mac 과 x86 Linux 컨테이너에서만 했다. 시연은 Windows 노트북에서 하므로
이 측정 결과로 OCR 설정값(oneDNN, 신뢰도 기준, 축소 하한)과 대안(영역 캡처, Windows 내장 OCR #67)을 정한다.

- 걸리는 시간: 설치 20~30분(처음 한 번) + 측정 30~40분
- 결과 기록: [`docs/ocr-poc.md`](ocr-poc.md) "실제 스크린샷 재측정" 표 → PR (Part of #7)

## 왜 Mac 으로는 안 되나

| 항목 | Mac (Apple Silicon) | Windows 노트북 (x86) |
| --- | --- | --- |
| 정확도 | 같다 (x86 컨테이너와 결과 동일) | 같다 |
| 속도 | 2~4배 빠르다 (640px 0.29초) | 직접 재야 한다 (x86 컨테이너 1.33초) |
| oneDNN 가속 | 쓰지 않는다 | 기본으로 쓰는데, 지금 버전에서 오류가 날 수 있다 (#71) |

스크린샷 수집과 정답 라벨 작성(아래 0단계)은 Mac 에서 미리 해도 된다.

## 0. 준비물

- [ ] **노트북 전원 연결**, Windows 전원 모드 "최고 성능" (설정 → 시스템 → 전원). 배터리면 속도가 크게 떨어진다
- [ ] 인터넷 (설치·모델 내려받기)
- [ ] **실제 게임 스크린샷** (#10 에서 정한 게임): 메뉴·간판(UI 글자)·대화창·자막 종류마다 3장 이상, **시연 해상도 그대로**
- [ ] 정답 파일 `tests/images/real/labels.json`: 화면의 영어 문장을 줄 단위로. 형식은 [`tests/images/real/README.md`](../tests/images/real/README.md)
  - 스크린샷은 저작권 때문에 커밋하지 않는다. 팀 드라이브로 공유하고 `labels.json` 만 커밋한다
  - 대화창·자막만 잘라서 재려면 `region` 도 적는다 (영역 캡처 비교용)
- [ ] 다른 무거운 프로그램(게임, 브라우저 탭 여러 개) 종료

## 1. 설치 (처음 한 번)

PowerShell 을 열고:

```powershell
winget install astral-sh.uv
winget install Git.Git
# 설치 후 PowerShell 을 닫았다 다시 연다 (PATH 반영)

git clone https://github.com/Albino403/Albino-server.git
cd Albino-server
uv sync --group ocr
uv run python scripts/prefetch_models.py     # OCR 모델 미리 받기
```

스크린샷 파일을 `tests\images\real\` 에 복사한다 (`labels.json` 에 적힌 파일 이름 그대로).

### PowerShell 준비 (측정할 때마다, 창을 새로 열면 다시)

스크립트 출력에 한글·기호가 있어서, 파일로 저장할 때 깨지지 않게 UTF-8 로 맞춘다.

```powershell
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()
$OutputEncoding = [Console]::OutputEncoding
mkdir results -Force
```

## 2. 환경 기록

결과표 "환경" 칸에 적는다. `ocr_real_benchmark.py` 출력 첫 줄에도 OS·CPU·버전이 나온다.

```powershell
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores
"{0:N0} GB" -f ((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
```

## 3. OCR 속도와 oneDNN (합성 이미지, 약 5분)

```powershell
uv run python scripts/ocr_benchmark.py --models v6_small --sizes full,half,region --mkldnn both `
  | Tee-Object results\ocr-synthetic.txt
```

- 마지막 표에 oneDNN **끔·켬** 두 줄씩 나온다. 켬이 오류면 "실패: ..." 로 적히고 측정은 계속된다.
- 기준: Mac 640px(half) **290ms**, x86 컨테이너 oneDNN 끔 **1330ms**, 목표 **1000ms 이하**.

| 결과 | 뜻 |
| --- | --- |
| 켬이 "실패" | 이 노트북도 #71 오류. `OCR_ENABLE_MKLDNN=false`(기본값) 유지 |
| 켬이 성공하고 끔보다 빠름 | 이 노트북 `.env` 에 `OCR_ENABLE_MKLDNN=true` 를 쓸 수 있다 |
| 켬이 성공했지만 비슷하거나 느림 | 기본값(끔) 유지 |

## 4. 실제 스크린샷 정확도·속도 (약 10~20분)

```powershell
uv run python scripts/ocr_real_benchmark.py --dump --mkldnn both | Tee-Object results\ocr-real.txt
```

- `full`(원본), `half`(640 축소), `region`(영역 캡처) × oneDNN 끔·켬. 서버 기본값(1280)은 `--sizes 1280` 을 더해 잰다 (#7)
- `--dump` 는 이미지마다 놓침·오인식·오검출을 보여 준다 → "오인식 사례" 표에 고른다
- 마지막 "신뢰도 기준값" 표: **"잃은 문장" 이 0 이면서 "오검출" 이 가장 적은 값**이 `OCR_MIN_CONFIDENCE` 후보 (지금 0.5)

## 5. 고해상도 (시연 해상도가 1440p 이상일 때만, 약 5분)

```powershell
uv run python scripts/ocr_resolution_benchmark.py --max-sides 640 | Tee-Object results\ocr-res.txt
uv run python scripts/ocr_resolution_benchmark.py --max-sides 640 --min-scale 0.375 `
  | Tee-Object -Append results\ocr-res.txt
```

작은 글자가 0/4 면 `OCR_MIN_SCALE=0.375` 가 필요하다. 대신 느려지므로 3초 목표 안인지 같이 본다 (#65).

## 6. 서버 왕복 지연 (약 5분)

서버를 실제 OCR 로 띄운다 (번역은 키가 없으면 mock). 3단계 결과로 oneDNN 값을 고른다.

```powershell
$env:MOCK_MODE = "false"; $env:TRANSLATOR_PROVIDER = "mock"; $env:RATE_LIMIT_PER_MINUTE = "0"
$env:OCR_ENABLE_MKLDNN = "false"     # 3단계에서 켬이 더 빨랐으면 "true"
uv run python scripts/serve.py
```

PowerShell 창을 하나 더 열고 (1단계 "PowerShell 준비" 를 다시 한 뒤):

```powershell
cd Albino-server
uv run python scripts/latency_probe.py --url http://localhost:8000 | Tee-Object results\latency-png.txt
uv run python scripts/latency_probe.py --url http://localhost:8000 --format jpeg `
  | Tee-Object results\latency-jpeg.txt
uv run python scripts/latency_probe.py --url http://localhost:8000 --images "tests/images/real/*.png" `
  | Tee-Object results\latency-real.txt
uv run python scripts/demo_check.py --url http://localhost:8000 | Tee-Object results\demo-check.txt
```

- `RATE_LIMIT_PER_MINUTE=0` 은 측정 중 429 로 멈추지 않게 요청 제한을 끈다 (#70)
- `demo_check.py` 는 번역이 mock 이라 번역 항목에 ⚠️ 가 나오는 것이 정상
- 끝나면 서버 창에서 `Ctrl+C`

## 7. 자동 배포 확인 (약 3분, #76)

```powershell
uv run python scripts/deploy_watch.py --interval 10
```

- `서버 시작` → `최신 (<커밋>)` 이 나오면 정상. `Ctrl+C` 로 끝내면 서버도 같이 꺼지는지 본다
  (`curl.exe http://localhost:8000/api/v1/health` 가 실패하면 정상)
- 이 노트북 저장소는 **main 브랜치, 커밋 안 된 변경 없음** 상태로 둔다. 측정 결과 파일은 `results\` 에 있어 상관없다
  (커밋하지 않는다)

## 8. 결과 판단

| 결과 (`half` = 640) | 다음 행동 |
| --- | --- |
| 1초 이하 | 그대로 진행. #67(Windows 내장 OCR)은 "필요 없음"으로 정리 |
| 1초 초과, oneDNN 켬이 성공하고 1초 이하 | 시연 노트북 `.env` 에 `OCR_ENABLE_MKLDNN=true` |
| 1초 초과, `region` 은 1초 이하 | 앱에서 영역 캡처(CAP-04)를 기본으로 (Flutter 팀과 #8) |
| 모두 1초 초과 | v6_tiny 모델 비교(`--models v6_small,v6_tiny`) → Windows 내장 OCR(#67) |
| 작은 글자를 놓침 (1440p 이상) | `OCR_MIN_SCALE=0.375` 검토 (#10) |
| 오검출이 많음 | 4단계 표로 `OCR_MIN_CONFIDENCE` 조정 |

## 9. 기록과 제출

1. `docs/ocr-poc.md` 의 "실제 스크린샷 재측정 → 결과" 표에서 **Windows 행**을 채운다 (`results\ocr-real.txt` 의 표).
   오인식 사례 표, 신뢰도 기준값도 채운다.
2. 3단계(합성)·6단계(지연) 결과는 표 아래에 짧게 붙인다. 지연 표는 [`docs/flutter-integration.md`](flutter-integration.md) 형식.
3. 결정이 필요한 값(oneDNN, `OCR_MIN_CONFIDENCE`, `OCR_MIN_SCALE`)은 #10 에 댓글로.
4. 브랜치 `docs/7-windows-measurement-result` → PR (본문 `Part of #7`). `results\` 폴더와 스크린샷은 커밋하지 않는다.

## 문제 해결

| 증상 | 해결 |
| --- | --- |
| `uv` / `git` 을 찾을 수 없음 | 설치 후 PowerShell 을 다시 연다 |
| `NotImplementedError: ... ConvertPirAttribute2RuntimeAttribute` | oneDNN 오류(#71). `OCR_ENABLE_MKLDNN=false` 로 (기본값) |
| 결과 파일 한글이 깨짐, `UnicodeEncodeError` | 1단계 "PowerShell 준비" 를 이 창에서 했는지 확인 |
| `uv sync` 중 파일 사용 중 오류 | 서버(`serve.py`, `deploy_watch.py`)를 끄고 다시 |
| 첫 실행이 매우 느림 | 모델 로드·내려받기. 벤치마크는 워밍업 뒤부터 잰다. 다시 실행하면 빨라진다 |
| 다른 PC 에서 서버 접속 안 됨 | 방화벽 "개인 네트워크 허용" ([deploy.md](deploy.md) 5절). 이 절차는 같은 PC(`localhost`)라 해당 없음 |
| `측정할 이미지 없음` | `tests\images\real\` 에 `labels.json` 의 파일 이름 그대로 넣었는지 확인 |

> 이 문서는 Mac 에서 작성했고 Windows 에서 아직 따라 해 보지 않았다. 다르게 동작하는 부분이 있으면 이 문서를 고친다.
