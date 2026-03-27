# 외부 공유 URL 배포 (Render)

이 프로젝트는 Flask 서버 + `index.html`이 통합되어 있어, Render에 올리면 바로 외부 URL로 공유 가능합니다.

## 1) GitHub에 업로드

Render는 Git 저장소 기반 배포가 기본입니다.

1. GitHub 새 저장소 생성
2. 현재 `freet` 폴더 파일 업로드
   - `web_app.py`
   - `sheet_ai_analyzer.py`
   - `index.html`
   - `requirements.txt`
   - `render.yaml`

## 2) Render에서 배포

1. [Render Dashboard](https://dashboard.render.com/) 로그인
2. **New +** → **Blueprint** 선택
3. GitHub 저장소 연결
4. `render.yaml` 자동 인식 확인 후 생성

## 3) 환경변수 설정

Render 서비스 설정에서 Environment Variables 추가:

- `GEMINI_API_KEY` = 발급받은 키
- (선택) `OPENAI_API_KEY` = OpenAI 키

## 4) 배포 완료 후 URL 공유

배포 완료되면 아래 형태의 URL이 생성됩니다.

- `https://eproad-adsync-ai.onrender.com`

이 URL이 실제 외부 공유용 주소입니다.

## 5) 확인

1. 생성 URL 접속
2. `서버 주소` 칸은 비워둔 상태로 사용 (기본값: 현재 도메인)
3. 스프레드시트 URL 넣고 분석 실행

---

### 주의

- 무료/저가 플랜은 첫 요청 지연(cold start)이 있을 수 있습니다.
- 비공개 구글 시트는 링크 공유(보기) 또는 OAuth 인증 버전이 필요합니다.
