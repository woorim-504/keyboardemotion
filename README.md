# 하루 키보드 감정 분석 고양이

로컬 PC에서 사용자가 입력한 한국어 텍스트를 하루 단위로 모아 TF-IDF 주요 단어와 감정 점수를 보여주는 작은 데스크톱 동반자 앱입니다. 좌측 하단의 고양이 위젯을 클릭하면 오늘의 요약 패널이 열립니다.

## 중요한 개인정보 원칙

- 입력 기록은 외부로 전송하지 않고 `data/mood_log.sqlite3`에만 저장합니다.
- 앱 화면에 기록 상태가 항상 표시됩니다.
- `기록 일시정지`, `오늘 기록 삭제`, `민감 앱 제외` 기능을 제공합니다.
- 비밀번호, 카드번호, 사적인 대화 등 민감한 입력이 있을 때는 반드시 일시정지하세요.

## 실행

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

## KOTE 모델 사용

기본 실행은 가벼운 내장 한국어 감정 사전으로 동작합니다. KOTE 계열 Hugging Face 모델을 쓰려면 아래 패키지를 추가 설치하세요.

```powershell
pip install transformers torch
```

그 뒤 앱에서 `KOTE 모델 사용`을 켜면 `searle-j/kote_for_easygoing_people` 모델을 로드합니다. 첫 실행에는 모델 다운로드 시간이 걸릴 수 있습니다.

KOTE는 Korean Online That-gul Emotions Dataset으로, 다양한 플랫폼 댓글 50,000개에 44개 정서 라벨을 붙인 데이터셋입니다. 참고: https://github.com/searle-j/KOTE

## 한글 입력 처리

Windows 한글 IME에서는 키보드 훅이 최종 한글이 아니라 두벌식 영문 키열을 받을 수 있습니다. 예를 들어 `rlqns dks whgdk`처럼 들어온 기록은 앱 안에서 `기분 안 좋아`로 변환한 뒤 TF-IDF와 감정분석에 사용합니다.
