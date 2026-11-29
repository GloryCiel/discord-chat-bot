# Discord Chat Bot

개인 Discord 서버에서 사용하는 AI 챗봇이자 음악 재생 봇입니다. AI 채팅은 Claude로
답하고, Claude를 쓸 수 없을 때는 Groq로 넘어갑니다.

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
├─ services/    # AI 대화 세션·요청 제한·대체 AI 전환, 음악 재생 유스케이스
├─ integrations/ # Claude·Groq·yt-dlp 등 외부 API 어댑터
├─ domain/      # AI 답변, 음악 트랙 등 공용 모델
├─ config/      # 환경변수 설정
└─ utils/       # 로깅과 메시지 유틸리티
```

Discord Cog는 입력과 응답만 담당하고, 실제 기능 흐름은 `services`에서 처리합니다.

## 환경변수

프로젝트 루트에 `.env` 파일을 생성합니다.

```env
DISCORD_TOKEN=your_discord_bot_token

# AI 채팅: 키가 둘 다 있으면 Claude가 기본, Groq가 대체입니다.
# 하나만 있으면 그것만 쓰고, 둘 다 없으면 AI 채팅이 꺼집니다.
ANTHROPIC_API_KEY=your_anthropic_api_key
GROQ_API_KEY=your_groq_api_key

# 아래는 선택 사항이며, 적힌 값이 기본값입니다.
# CLAUDE_MODEL=claude-sonnet-5-5
# GROQ_MODEL=qwen/qwen3.6-27b
# AI_SYSTEM_PROMPT=optional_custom_prompt
# AI_TIMEZONE=Asia/Seoul
# AI_USER_MESSAGES_PER_MINUTE=10
```

`.env`는 Git에 커밋하지 않습니다.

## AI 채팅 동작

- **Claude에서 Groq로 전환**: Claude 호출이 실패하면 그 답변은 Groq가 대신합니다.
  크레딧 소진, 지출 한도 도달, 잘못된 API 키처럼 다시 시도해도 안 되는 문제면
  1시간 동안 Claude를 건너뛰고 Groq만 쓴 뒤 다시 Claude를 시도합니다. Groq가 답한
  메시지에는 `Groq 모델로 답변했습니다`라는 작은 문구가 붙습니다.
- **거절된 요청**: Claude가 안전상의 이유로 답변을 거절한 요청은 Groq로 넘기지 않고
  답변할 수 없다고 안내합니다. 일부 거절은 Anthropic 서버가 자체적으로 다른 Claude
  모델로 다시 시도합니다(server-side fallback).
- **현재 시각**: 각 메시지 앞에 보낸 시각(`AI_TIMEZONE` 기준)을 붙여 AI에 전달하므로
  오늘 날짜와 시각을 알고 답합니다.
- **요청 제한**: 한 사용자가 1분에 `AI_USER_MESSAGES_PER_MINUTE`개까지만 AI에 보낼 수
  있습니다. 넘으면 한 번 안내한 뒤 무시합니다. `0`이면 제한하지 않습니다.
- **대화 기록**: 주고받은 대화를 15쌍까지 기억하고, 넘으면 최근 10쌍만 남깁니다.
  봇을 재시작하면 모든 대화가 종료됩니다.
- **글자 없는 메시지**: 사진이나 스티커만 보낸 메시지는 무시합니다.
- **사용량 확인**: Claude가 답할 때마다 사용한 토큰 수가 로그에 남습니다
  (`Claude reply from ...`).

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
2. `.env`를 준비합니다.
3. `compose.yaml`로 Container Manager 프로젝트를 생성합니다.

### 업데이트

코드와 패키지는 모두 이미지 안에 들어갑니다. 그래서 어떤 파일을 바꾸든 방법은
하나입니다.

1. 프로젝트 폴더의 파일을 새 버전으로 교체합니다. `.env`는 그대로 둡니다.
2. Container Manager에서 프로젝트를 **중지**하고 **정리**한 뒤 **빌드**합니다.

SSH로는 프로젝트 폴더에서 아래 명령이 2번과 같은 일을 합니다. `discord-chat`은
Container Manager의 프로젝트 이름입니다.

```bash
sudo docker compose -p discord-chat down && sudo docker compose -p discord-chat up -d
```

컨테이너를 재시작하는 것만으로는 바뀐 파일이 반영되지 않습니다. 빌드는 바뀐
단계만 다시 실행하므로, 코드만 바뀌었다면 금방 끝납니다. 기본 이미지나 FFmpeg
단계부터 다시 실행되면 10분 넘게 걸릴 수 있습니다.

정리를 건너뛰면 컨테이너가 교체되면서 Container Manager에
`1a2b3c4d5e6f_discord-chat-bot` 같은 임시 이름으로 표시되고, 그 화면에서는 로그가
열리지 않습니다. 봇은 정상 동작하며, 위 순서대로 다시 하면 이름이 돌아옵니다.

빌드 창에 Dockerfile 단계 없이 `Recreate`만 나오면 이미지가 다시 만들어지지 않은
것입니다. 그럴 때는 프로젝트를 중지하고 정리한 다음, 이미지 목록에서 이 프로젝트의
이미지를 지우고 다시 빌드합니다.

## 테스트

```bash
uv run python -m unittest discover -s tests -v
```

## License

Copyright (c) 2025-2026 GloryCiel

All rights reserved. The source is public for reference only. Copying, distribution, or use without the author's permission is not allowed.
