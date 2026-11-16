# 유튜브/강의 다운로더 & 자막 생성기 v5.0

유튜브 영상 다운로드와 AI 자막 생성을 통합한 데스크톱 애플리케이션입니다.

## v5.0 주요 업데이트

### 버그 수정
| 문제 | 수정 내용 |
|------|----------|
| MP3 선택 시 MP4 생성 | `preferredquality` 옵션 추가, 출력 경로 정확히 계산 |
| 대기열 추가 버튼 누락 | "대기열 추가"와 "시작" 버튼 분리 |
| 재시도 로직 미작동 | 실패 후 재시도 정상 동작 |
| 중복 건너뛰기 화질 미구분 | 화질별 아카이브 파일 분리 |

### 신규 기능

#### 핵심 기능
- **다운로드 후 자동 자막 생성**: "완료 후 자막 생성" 체크박스로 워크플로우 자동화
- **플레이리스트/채널 다운로드**: URL 입력 후 "플레이리스트 추출" 버튼으로 전체 영상 추가
- **특정 구간 다운로드/변환**: 시작/종료 시간 입력으로 원하는 부분만 처리
- **인앱 유튜브 검색**: 검색 탭에서 직접 검색하고 대기열에 추가

#### UI/UX 개선
- **다크 모드**: 설정 탭에서 라이트/다크/시스템 테마 선택
- **드래그 앤 드롭**: URL과 파일을 드래그하여 추가 (tkinterdnd2 필요)
- **개별 항목 진행률**: 대기열의 각 항목별 진행 상태 표시

#### 고급 기능
- **화자 이름 편집**: SPEAKER_00 → 실제 이름으로 변경
- **클라우드 업로드**: Google Drive, Dropbox 자동 업로드

## 설치

Tkinter가 포함된 Python 3.11 이상과 FFmpeg(`ffmpeg`, `ffprobe`)가 필요합니다.
최신 YouTube 영상 다운로드에는 Deno도 설치해 주세요. macOS에서 Homebrew를 사용한다면 `brew install ffmpeg deno`로 설치할 수 있습니다.

```bash
python3 -m venv venv
venv/bin/python -m pip install -r requirements.txt
```

기존 설치를 업데이트할 때도 위의 의존성 설치 명령을 실행하세요. 자막 생성에 사용되는 faster-whisper와 호환되는 PyAV가 설치됩니다.

### 선택적 의존성
```bash
# 화자 분리
pip install pyannote.audio

# 번역
pip install deep-translator

# 드래그앤드롭
pip install tkinterdnd2

# Google Drive 업로드
pip install google-api-python-client google-auth-oauthlib

# Dropbox 업로드
pip install dropbox
```

## 실행
```bash
venv/bin/python main.py
```

macOS에서는 설치 후 저장소 안의 `YouTubeDownloader.app`을 Finder에서 열 수 있습니다. 응용 프로그램 폴더에 바로가기를 추가하려면 저장소를 원하는 위치에 둔 뒤 `./scripts/install_shortcut.sh`를 실행하세요.

## 사용법

### 다운로드 탭
1. URL 입력 (단일 영상 또는 플레이리스트)
2. 필요시 구간 설정 (시작/종료 시간)
3. 화질 선택 및 옵션 설정
4. "+ 대기열 추가" 클릭
5. 원하는 만큼 반복 후 "▶ 시작" 클릭

### 검색 탭
1. 검색어 입력 후 Enter 또는 "검색" 클릭
2. 결과에서 원하는 항목 선택
3. "선택 항목 다운로드 대기열에 추가" 클릭

### 자막 생성 탭
1. 파일 선택 또는 드래그앤드롭
2. Whisper 모델 및 언어 선택
3. 출력 형식 선택 (SRT, TXT, VTT, JSON)
4. 필요시 화자 분리, 번역 옵션 활성화
5. "▶ 시작" 클릭

### 설정 탭
- 저장 경로 설정
- 쿠키 파일 설정 (로그인 필요 영상용)
- 테마 선택 (라이트/다크/시스템)
- 클라우드 서비스 인증

## 파일 구조
```
youtube_downloader_v5/
├── main.py           # 진입점
├── config.py         # 설정 및 상수
├── utils.py          # 유틸리티 함수
├── dependencies.py   # 의존성 체크
├── downloader.py     # 다운로드 워커
├── transcriber.py    # 자막 변환 워커
├── cloud_uploader.py # 클라우드 업로드
├── gui.py            # GUI 애플리케이션
└── README.md         # 이 파일
```

## 구간 다운로드/변환 형식
- `HH:MM:SS` (예: 01:30:00)
- `MM:SS` (예: 05:30)
- 초 단위 (예: 330)

## 클라우드 업로드 설정

### Google Drive
1. [Google Cloud Console](https://console.cloud.google.com/)에서 프로젝트 생성
2. Drive API 활성화
3. OAuth 2.0 클라이언트 ID 생성 (데스크톱 앱)
4. credentials.json 다운로드
5. 설정 탭에서 "Google Drive 인증" 클릭 후 파일 선택

### Dropbox
1. [Dropbox App Console](https://www.dropbox.com/developers/apps)에서 앱 생성
2. 액세스 토큰 생성
3. 설정 탭에서 "Dropbox 인증" 클릭 후 토큰 입력

## 문제 해결

### "yt-dlp 미설치" 오류
```bash
pip install yt-dlp
```

### GPU 가속이 안 됨
```bash
# CUDA 지원 PyTorch 설치
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118
```

### 화자 분리가 안 됨
1. HuggingFace 계정 생성
2. [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1) 모델 사용 동의
3. 설정 탭에서 HuggingFace 토큰 입력

## 라이선스
MIT License
