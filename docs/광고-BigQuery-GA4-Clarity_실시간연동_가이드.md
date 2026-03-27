# 광고 데이터 + 행동 데이터(GA4, Clarity) BigQuery 실시간 연동 가이드

> **목적**: 광고 데이터와 행동 데이터(GA4, Clarity)를 BigQuery에서 통합해, 실시간에 가깝게 분석하고 광고 효율을 개선하기  
> **대상**: 광고팀 ↔ 개발팀(GA4, Clarity, Google Cloud 설정 담당) 정보 교환용

---

## 1. 전체 구조 요약

| 데이터 소스 | BigQuery 연동 방식 | “실시간” 수준 | 개발 필요 여부 |
|------------|-------------------|----------------|----------------|
| **GA4** | GA4 Admin에서 BigQuery 링크 설정 | **1~2시간 지연** (Streaming 사용 시) | ❌ 설정/권한만 |
| **Google Ads** | BigQuery Data Transfer Service | **일 배치** (보통 다음날) | ❌ 설정/권한만 |
| **Clarity** | 공식 BigQuery 연동 없음 → API + 파이프라인 | **주기 수집** (예: 1~3일 구간) | ⚠️ API 호출 → BQ 적재 스크립트 필요 |

- **진짜 “실시간”**에 가까운 건 **GA4 Streaming Export** (1~2시간 지연).
- **Google Ads**는 공식 경로는 **일 단위** 전송이므로, “실시간”이 필요하면 서드파티 ETL(예: Estuary 등) 검토.
- **Clarity**는 BigQuery로 자동 연동이 없어, **Data Export API + Cloud Function/스케줄러**로 주기적으로 BigQuery에 넣는 구성을 개발팀이 만들면 됨.

---

## 2. GA4 → BigQuery (설정만으로 연동, “실시간”에 가장 가까움)

### 2.1 담당 역할
- **GA4 설정**: GA4 속성 편집자 이상
- **Google Cloud**: BigQuery 프로젝트 **Owner** (또는 아래 권한 보유)

### 2.2 사전 준비 (Google Cloud)
1. [Google Cloud Console](https://console.cloud.google.com) 접속
2. 프로젝트 생성 또는 기존 프로젝트 선택
3. **BigQuery API** 사용 설정 (APIs & Services → Library → BigQuery API → Enable)
4. 결제 계정 연결 (Sandbox는 60일 제한 있음)

### 2.3 GA4에서 BigQuery 링크 걸기
1. **GA4** → **관리(Admin)** → **제품 연결(Product Links)** → **BigQuery 링크(BigQuery Links)**
2. **링크 만들기** 클릭
3. **Google Cloud 프로젝트** 선택
4. **데이터 위치(리전)** 선택 (한번 정하면 변경 어려우므로 주의)
5. **데이터 스트림** 선택 (웹 / iOS / Android 등)
6. **내보내기 유형** 선택:
   - **일일 내보내기(Daily)**: 전날 데이터를 다음날 한 번에 → 24시간+ 지연
   - **스트리밍(Streaming)**: **1~2시간 지연** → 실시간에 가장 가까움 ✅
7. (선택) 제외할 이벤트 설정
8. 저장

### 2.4 권한 확인
- 링크 생성 시 `firebase-measurement@system.gserviceaccount.com` 서비스 계정이 생성됨
- 이 계정에 해당 BigQuery 데이터셋에 대한 **BigQuery 데이터 소유자** 역할이 있어야 함 (없으면 수동 부여)

### 2.5 비용·제한
- 스트리밍: 약 **$0.05/GB** (이벤트 약 60만 건/GB)
- 일일 내보내기: 표준 GA4는 **일 100만 이벤트** 제한 (초과 시 일일 내보내기 일시 중단 가능)

**정리**: 개발 없이 **GA4 Admin + GCP 권한**만으로 실시간에 가까운(1~2시간) 행동 데이터를 BigQuery에서 사용 가능.

---

## 3. Google Ads → BigQuery (설정만으로 연동, 일 배치)

### 3.1 담당 역할
- **Google Ads**: 읽기 권한
- **BigQuery**: 쓰기 권한, 결제 활성화된 GCP 프로젝트

### 3.2 설정 절차
1. **Google Cloud Console** → **BigQuery** → **데이터 전송(Data transfers)**
2. **전송 만들기(Create transfer)** → 소스 **Google Ads** 선택
3. 설정:
   - **일정**: 매일 (원하는 시간, 예: 오전)
   - **대상 데이터셋**: BigQuery 데이터셋
   - **Google Ads 고객 ID** (또는 MCC ID)
4. (선택) 이메일 알림
5. 저장

### 3.3 “실시간”에 대한 한계
- 공식 **BigQuery Data Transfer Service**는 **일 단위** 전송 (보통 7일 리프레시, 최대 30일)
- **진짜 실시간**이 필요하면:
  - 서드파티 ETL(예: Estuary Flow 등)로 실시간 동기화 검토
  - 또는 일 배치로 받고, “전날 기준 실시간 대시보드”로 활용

**정리**: 광고 비용/클릭 등 **광고 데이터**는 설정만으로 BigQuery에 **일 단위**까지 연동 가능. 실시간은 별도 도구/개발 필요.

---

## 4. Clarity → BigQuery (API + 파이프라인 필요)

### 4.1 현재 가능한 것
- **Clarity Data Export API** (REST, JWT 인증)로 대시보드 성격의 집계 데이터를 JSON으로 받기 가능
- **기간**: 최근 1일 / 2일 / 3일
- **차원**: URL, Channel, Campaign, OS, Country, Device, Browser 등
- **제한**: 프로젝트당 **일 10회** 요청 등

### 4.2 BigQuery와의 관계
- Clarity에는 **BigQuery 공식 커넥터/전송 서비스가 없음**
- 따라서 **“Clarity API 호출 → 데이터 가공 → BigQuery 적재”**를 **스케줄로 돌리는 파이프라인**이 필요 (개발팀 작업)

### 4.3 개발팀이 할 수 있는 구현 예시
1. **Cloud Function** (또는 Cloud Run):  
   - Clarity Data Export API 호출 (JWT 토큰은 Clarity 설정에서 발급)
   - 응답 JSON 파싱 후 BigQuery 테이블에 INSERT (스트리밍 삽입 또는 배치 로드)
2. **Cloud Scheduler**:  
   - 위 함수를 예: 6시간마다 또는 1일 1회 호출
3. **BigQuery**:  
   - 테이블 스키마 정의 (Clarity API 응답 필드에 맞춤)

이렇게 하면 “실시간”은 아니지만 **주기적으로** Clarity 데이터가 BigQuery에 쌓이고, GA4·Google Ads와 같은 데이터웨어하우스에서 통합 분석 가능.

**정리**: Clarity는 **API + 권한(토큰)** 설정과, **연동 스크립트/스케줄러** 개발이 필요. 광고팀은 “어떤 지표/차원을 BigQuery에서 쓰고 싶은지”만 정리해 주고, 개발팀이 API 스펙과 BigQuery 스키마를 맞추면 됨.

---

## 5. “실시간” 연동이 실제로 어떻게 진행되는지

### 5.1 데이터 흐름 (개념)

```
[광고 노출/클릭]     [사이트 행동]
       │                    │
       ▼                    ▼
 Google Ads            GA4 (스트리밍)
       │                    │
       │                    │ 1~2시간 지연
       ▼                    ▼
 BigQuery Data      BigQuery (GA4 스트리밍 테이블)
 Transfer (일 1회)            │
       │                    │
       └──────────┬─────────┘
                  ▼
         BigQuery 내 통합 분석
         (공통 키: 날짜, 캠페인, 세션/사용자 등으로 조인)

 Clarity (별도 파이프라인)
       │
       ▼ API (주기 호출)
 Cloud Function → BigQuery 테이블
       │
       └─────────────────────┘
                  ▼
         같은 BigQuery에서 GA4·Ads와 함께 분석
```

### 5.2 “실시간”의 의미 정리
- **GA4**: 스트리밍 선택 시 **1~2시간 지연** → 실시간에 가장 가까움
- **Google Ads**: 공식 경로는 **일 배치**; 실시간은 서드파티 또는 자체 개발
- **Clarity**: **주기 수집**(예: 6시간/1일) → “준실시간” 수준

전체를 “실시간”으로 쓰려면 **GA4 스트리밍 + (선택) Google Ads 서드파티/자체 파이프라인 + Clarity 주기 수집**을 조합하는 형태가 됩니다.

---

## 6. 광고팀 ↔ 개발팀 미팅 전 체크리스트

### 6.1 광고팀이 정리해 둘 것
- [ ] 분석에 꼭 필요한 **지표·차원** (예: 캠페인별 전환, 세션당 체류시간, 이탈률)
- [ ] “실시간”이 **어느 수준**인지 (1~2시간? 당일 종료 후? 다음날?)
- [ ] 사용할 **Google Ads 계정(또는 MCC)** 및 GA4 속성

### 6.2 개발/인프라팀이 정리해 둘 것
- [ ] **GCP 프로젝트** 및 BigQuery 데이터셋 (리전 포함)
- [ ] **GA4** BigQuery 링크 여부, **Streaming** 사용 여부
- [ ] **Google Ads** BigQuery Data Transfer 설정 여부
- [ ] **Clarity** 프로젝트 ID, Data Export API 토큰 발급 가능 여부
- [ ] Clarity → BigQuery 파이프라인 구현 범위 (Cloud Function + Scheduler 등)

### 6.3 한 번에 맞춰볼 정보
- BigQuery **데이터셋 이름·위치**
- GA4 **속성 ID**, **스트림 유형**(웹/앱)
- Google Ads **Customer ID**
- Clarity **Project ID**, API 사용 가능 계정

---

## 7. 참고 링크

- [GA4 BigQuery 내보내기 설정 (공식)](https://support.google.com/analytics/answer/9823238)
- [GA4 BigQuery Export 문서 (스트리밍/일일)](https://support.google.com/analytics/answer/9358801)
- [Google Ads 데이터 BigQuery로 로드 (공식)](https://cloud.google.com/bigquery/docs/google-ads-transfer)
- [Clarity Data Export API (Microsoft Learn)](https://learn.microsoft.com/en-us/clarity/setup-and-installation/clarity-data-export-api)

---

*이 문서는 내부/외부 개발자와 광고팀이 “실시간 연동” 방식을 공통으로 이해하고, 세팅 및 미팅 시 정보 교환을 위해 작성된 요약입니다.*
