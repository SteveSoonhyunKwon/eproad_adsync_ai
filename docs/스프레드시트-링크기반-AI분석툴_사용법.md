# 스프레드시트 링크 기반 AI 분석툴 사용법

권한 이슈로 Google Apps Script를 쓰기 어려울 때, 로컬에서 스프레드시트 링크를 직접 읽어 분석하는 방식입니다.

## 1) 준비

- Python 3.9+ 설치
- 분석 대상 시트가 아래 중 하나여야 함
  - 링크가 있는 사용자에게 `보기` 허용
  - 또는 공개(Public) 상태

> 주의: 링크 접근 권한이 없으면 CSV 내보내기를 읽지 못합니다.

## 2) 실행 파일

- `sheet_ai_analyzer.py`

## 3) 기본 실행

```bash
python sheet_ai_analyzer.py --url "https://docs.google.com/spreadsheets/d/문서ID/edit?gid=1576883370#gid=1576883370"
```

- 실행 후 루트 경로에 `analysis-report.md` 생성

## 4) AI 심화 분석 포함 (OpenAI / Gemini)

### OpenAI 사용

```bash
python sheet_ai_analyzer.py --provider openai --model "gpt-4.1-mini" --url "시트URL" --openai-api-key "sk-..."
```

또는 환경변수:

```bash
set OPENAI_API_KEY=sk-...
python sheet_ai_analyzer.py --provider openai --model "gpt-4.1-mini" --url "시트URL"
```

### Gemini 사용

```bash
python sheet_ai_analyzer.py --provider gemini --model "gemini-1.5-flash" --url "시트URL" --gemini-api-key "AIza..."
```

또는 환경변수:

```bash
set GEMINI_API_KEY=AIza...
python sheet_ai_analyzer.py --provider gemini --model "gemini-1.5-flash" --url "시트URL"
```

## 5) 출력 파일명 변경

```bash
python sheet_ai_analyzer.py --url "시트URL" --out "freet-report.md"
```

## 6) 동작 방식

1. URL에서 `sheet_id`, `gid`를 파싱
2. Google Sheets CSV export endpoint로 데이터 수집
3. 기본 지표(CTR/CVR/CPC/CPA/ROAS) 자동 계산
4. API 키가 있으면 AI 인사이트/예산재배분/액션아이템 자동 생성

## 7) 자주 발생하는 문제

- `데이터가 없습니다`:
  - URL의 `gid` 확인
  - 대상 탭 첫 행이 헤더인지 확인
- `권한 오류`:
  - 시트 공유 설정을 `링크가 있는 사용자 보기 가능`으로 변경
- `AI 호출 오류`:
  - API 키 유효성, 결제 상태, 네트워크 확인
