# Discord Chat Bot

개인 Discord 서버에서 사용하는 Groq AI 챗봇이자 음악 재생 봇입니다.

## 명령어

- `/chat`: 현재 채널에서 사용자별 AI 대화 시작
- `/end`: 현재 사용자의 AI 대화 종료 및 기록 초기화
- `/help`: 등록된 명령어 표시
- `/music_play query:<검색어 또는 URL>`: 음성 채널에서 음악 재생 또는 큐 추가
- `/music_pause`, `/music_resume`: 음악 일시정지·재개
- `/music_skip`: 현재 곡 건너뛰기
- `/music_queue`: 현재 곡과 대기열 표시
- `/music_stop`: 재생 중단 및 대기열 초기화
- `/music_leave`: 재생 중단 후 음성 채널 퇴장

## 구조

```text
src/
├─ bot/         # Discord 앱 생성과 명령어 동기화
├─ cogs/        # Discord 명령어와 이벤트
├─ services/    # AI 세션 및 음악 재생 유스케이스
├─ integrations/ # Groq·yt-dlp 등 외부 API 어댑터
├─ ai/          # Groq 대화 처리
├─ config/      # 환경변수 설정
└─ utils/       # 로깅과 메시지 유틸리티
```

Discord Cog는 입력과 응답만 담당하고, 실제 기능 흐름은 `services`에서 처리합니다.

## 환경변수

프로젝트 루트에 `.env` 파일을 생성합니다.

```env
DISCORD_TOKEN=your_discord_bot_token

GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=qwen/qwen3.6-27b
# AI_SYSTEM_PROMPT=optional_custom_prompt

```

`.env`는 Git에 커밋하지 않습니다.

## 로컬 실행

패키지와 Python 버전은 [uv](https://docs.astral.sh/uv/)로 관리합니다. Python 3.12는
`.python-version`에 고정되어 있으며 uv가 필요하면 자동으로 내려받습니다.

```bash
uv sync
uv run python main.py
```

### 패키지 추가·변경

패키지 목록은 `pyproject.toml`, 정확한 버전은 `uv.lock`에 기록됩니다. Docker 이미지는
`requirements.txt`로 설치하므로, 패키지를 바꾼 뒤에는 `requirements.txt`도 다시
만들어야 합니다.

```bash
uv add <패키지>                     # 추가 (제거는 uv remove <패키지>)
uv lock --upgrade-package yt-dlp    # 특정 패키지만 최신으로
uv export --no-hashes --no-dev --format requirements-txt -o requirements.txt
```

yt-dlp는 예외로, 컨테이너가 시작될 때마다 최신 버전을 자동으로 설치합니다. YouTube
재생이 갑자기 안 되면 컨테이너를 재시작하면 됩니다. 설치에 실패하면(인터넷 문제 등)
`requirements.txt`에 고정된 버전으로 그대로 실행됩니다. 로컬에서는 가끔
`uv lock --upgrade-package yt-dlp`로 올려 줍니다.

음악 재생에는 시스템 FFmpeg가 필요합니다. Docker 이미지에는 FFmpeg가 자동으로
설치됩니다.

## Synology Container Manager

1. 저장소 파일을 NAS의 프로젝트 폴더에 복사합니다.
2. `.env`와 `secrets/gcp-service-account.json`을 준비합니다.
3. `compose.yaml`로 Container Manager 프로젝트를 생성합니다.

`main.py`와 `src`는 컨테이너에 읽기 전용으로 마운트됩니다. Python 코드만 수정한
경우에는 이미지 재빌드 없이 컨테이너를 재시작하면 적용됩니다. `requirements.txt`
또는 `Dockerfile`이 변경된 경우에는 이미지를 다시 빌드해야 합니다. 음악 기능을
처음 배포할 때는 FFmpeg와 Discord 음성 패키지 설치를 위해 반드시 재빌드합니다.

## 테스트

```bash
uv run python -m unittest discover -s tests -v
```

## License

Copyright (c) 2024 Gloryciel

All rights reserved. This project is proprietary and confidential. Unauthorized copying, distribution, or use without explicit permission from the author is prohibited.
