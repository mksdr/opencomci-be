# 🏫 Comci Timetable Backend Service (FastAPI)

FastAPI와 SQLite(SQLAlchemy ORM)를 기반으로 '컴시간알리미'의 실시간 주간 시간표 데이터를 크롤링하고, 관계형 데이터베이스로 정규화 적재하여 제공하는 REST API 백엔드 서비스입니다. 

이 문서는 FE(Frontend)와의 통합 및 추가 시스템 확장을 위해 백엔드의 핵심 설계 맥락(복호화 알고리즘, DB 스키마, API 명세, 동기화 아키텍처)을 즉시 파악할 수 있도록 구성되었습니다.

---

## 🛠️ Tech Stack & Dependencies

- **Core Framework**: FastAPI (v0.138.1) & Uvicorn (v0.49.0)
- **Database ORM**: SQLAlchemy (v2.0.51) & SQLite
- **Background Scheduler**: APScheduler (v3.11.3)
- **Data Scraper**: Requests (v2.34.2)
- **Serialization & Validation**: Pydantic v2 (v2.13.4)

---

## 📂 Project Structure & Module Descriptions

```text
컴시간BE/
├── database.py             # SQLAlchemy Engine 설정 및 DB Session 의존성 주입 정의
├── models.py               # SQLite 테이블 매핑용 ORM 모델 선언 (Cascade, Constraints)
├── schemas.py              # Pydantic v2 직렬화(Request/Response) 모델 선언
├── crud.py                 # DB CRUD 및 공통 통합 동기화(sync_school_data) 서비스 정의
├── crawler.py              # 컴시간 API 암호화 쿼리 전송 및 수학적 복호화 디코딩 파서
├── scheduler.py            # APScheduler 기반 새벽 3시 48시간 주기 분산 업데이트 배치
├── main.py                 # FastAPI 인스턴스, v1 라우팅 설정, Lifespan 라이프사이클 관리
├── test_db.py              # DB CRUD 연동 테스트 스크립트
├── test_api.py             # FastAPI TestClient 모의 API 통합 테스트 스크립트
└── test_scheduler.py       # 스케줄러 배치 필터 및 딜레이 동작 단위 테스트 스크립트
```

### 핵심 모듈 및 리팩토링 사항
- **[crud.py](crud.py)**: 기존에 API 핸들러(`main.py`)와 백그라운드 배치 작업(`scheduler.py`)에 중복 적재되어 있던 실시간 데이터 동기화 알고리즘을 단일 트랜잭션 서비스 함수인 `sync_school_data`로 통합하였습니다.
- **[crawler.py](crawler.py)**: 컴시간 API의 불규칙한 데이터 교환 포맷(EUC-KR 디코딩, 변경 접두사 처리 등)을 처리하기 위한 로우레벨 디코딩 및 수학적 복호화 연산을 격리하여 제공합니다.
- **[scheduler.py](scheduler.py)**: 새벽 시간대 서버 과부하를 막기 위한 대기(Random Delay) 로직을 갖추고 있으며, 48시간 경과 여부를 판별하여 만료된 학교를 자동으로 동기화합니다.

---

## 🔍 Comci Decoding & Sync Mechanism (데이터 디코딩 및 동기화 설계)

컴시간알리미 API 응답은 경량화를 위해 특정 수식으로 압축/암호화되어 전송됩니다. [crawler.py](crawler.py)에 구현된 핵심 파싱 흐름은 다음과 같습니다.

### 1. 요청 쿼리 암호화
- 컴시간 규칙에 맞춰 `73629_{school_code}_0_{week_index}` 형태의 원본 문자열을 생성합니다. (예: `73629_26203_0_1`)
- 이 값을 **Base64**로 인코딩하여 쿼리 매개변수로 전송합니다.
  - URL 예시: `http://comci.net:4082/36179?NzM2MjlfMjYyMDNfMF8x`

### 2. 응답 데이터의 특수 예외 처리
- **Null 바이트 제거**: 컴시간 서버의 버퍼 고정 크기 전송 문제로 인해 응답 본문 맨 뒷부분에 수많은 `\x00` Null 바이트가 포함됩니다. 이 바이트들을 `.strip('\x00').strip()`으로 지워내야 올바른 JSON 파싱이 가능합니다.
- **인코딩 설정**: 응답 문자열 한글 디코딩을 방지하기 위해 `response.encoding = response.apparent_encoding` 처리를 선언합니다.

### 3. 수학적 복호화 알고리즘
- 일일 변동 시간표(`자료147`) 셀 데이터의 정수값 `cell_value`가 주어지면, 다음과 같이 교사/과목의 local index를 역산해 냅니다.
  1. **변동 여부 감지**: 셀 값의 맨 앞부분에 `>` 접두사가 붙어있다면, 기본 시간표 대비 변경된 교시(`is_changed = True`)로 식별하며, 기호를 제거하고 숫자만 취합니다.
  2. **교사 인덱스**: `teacher_idx = cell_value % 1000` (뒤의 3자리는 항상 교사 고유 인덱스)
  3. **과목 인덱스**: `subject_idx = (cell_value // 1000) % sep_value` (`sep_value`는 동적 분리 변수이며, 기본값 100)
  4. **마스터 조회**: 매핑 테이블에서 해당 인덱스의 교사명(`자료446`)과 과목명(`자료492`)을 대입해 최종 텍스트 데이터를 해독합니다.

### 4. 통합 동기화 서비스 (`sync_school_data`)
[crud.py](crud.py)의 `sync_school_data`는 단일 트랜잭션 내에서 다음 프로세스를 보장합니다.
- **교사/과목 UPSERT**: 학교 마스터 데이터의 무결성을 깨뜨리지 않고 인덱스 기준으로 교사명과 과목명을 갱신합니다.
- **멱등성(Idempotency) 보장**: 시간표 데이터가 중복 적재되거나 누락되는 것을 막기 위해, 수집 대상 주의 시간표 데이터를 일괄 삭제한 후 새 데이터를 대량 적재(Bulk Insert)하는 **Delete-Insert 패턴**을 사용합니다.
- **스케줄러와 API 통합**: 동일한 서비스 함수를 공유함으로써 비즈니스 로직 변경 시 유지보수 지점을 하나로 최소화했습니다.

---

## 🗄️ Database Schema Plan

SQLite 관계형 데이터베이스로 정규화된 4개의 테이블 구조입니다. [models.py](models.py)에 선언되어 있습니다.

```mermaid
erDiagram
    schools ||--o{ teachers : "manages"
    schools ||--o{ subjects : "manages"
    schools ||--o{ timetables : "contains"
    
    schools {
        int id PK "Auto Increment"
        int school_code UK "Unique Comci Code (e.g. 26203)"
        varchar name "School Name"
        varchar region "Region (e.g. 경기, 충북)"
        datetime last_synced_at "Last auto-sync timestamp"
    }
    teachers {
        int id PK
        int school_code FK "schools.school_code (CASCADE ON DELETE)"
        int code_index "Local teacher index"
        varchar name "Teacher Name"
    }
    subjects {
        int id PK
        int school_code FK "schools.school_code (CASCADE ON DELETE)"
        int code_index "Local subject index"
        varchar name "Subject Name"
    }
    timetables {
        bigint id PK "SQLite custom variant"
        int school_code FK "schools.school_code (CASCADE ON DELETE)"
        date date "Actual class target date (YYYY-MM-DD)"
        int grade "1 ~ 3"
        int class_num "Class number"
        int weekday "1:Mon ~ 5:Fri"
        int period "1 ~ 8"
        varchar subject_name "Resolved Subject Text"
        varchar teacher_name "Resolved Teacher Text"
        boolean is_changed "Default schedule modified flag"
    }
```

- **복합 유니크 제약**: `teachers` 및 `subjects` 테이블은 `(school_code, code_index)` 복합 유니크 키를 지정해 캐시 데이터 중복을 방지합니다.
- **종속 삭제(Cascade)**: `schools` 레코드가 제거되면 연관된 마스터 정보 및 시간표 일체가 `CASCADE` 룰에 의해 안전하게 동반 삭제됩니다.

---

## ⚡ API Endpoint Specification

모든 REST API 라우트는 `/v1` 프리픽스로 묶여 노출됩니다. [main.py](main.py)를 확인하세요.

### 1. 학교 신규 등록 및 최초 동기화
- **`POST /v1/schools`**
  - **Request Body**: `{"school_code": 26203, "name": "컴시테스트고등학교", "region": "경기"}`
  - **Status Code**: `201 Created`
  - **Description**: 새로운 학교 코드를 DB에 등록하고, 즉시 최초 데이터 동기화를 비동기 예외 격리 하에 실행합니다.
  - **Error Case**: 이미 등록된 `school_code`일 경우 동일 학교 정보를 반환합니다.

### 2. 등록된 학교 리스트 조회
- **`GET /v1/schools`**
  - **Response**: DB에 동기화되어 저장되어 있는 학교 전체 객체 목록 (`SchoolResponse[]`).

### 3. 학교명 검색 (컴시간 서버 연동)
- **`GET /v1/schools/search`**
  - **Query Params**: `query` (검색 키워드, 예: `제일`, `김포`)
  - **Description**: 컴시간 알리미 서버의 검색 API를 릴레이 호출하여 일치하는 학교 코드와 지역 정보를 반환합니다.

### 4. 실시간 컴시간 데이터 강제 동기화 (Crawl & Update)
- **`POST /v1/schools/{school_code}/sync`**
  - **Query Params**: `week_index` (기본값: 1, 1: 이번주, 2: 다음주...)
  - **Description**: 특정 학교를 지정하여 컴시간 원본 데이터를 강제 크롤링 및 UPSERT 동기화합니다.
  - **Response**: 동기화 성공 상태 및 저장된 데이터 건수 정보.

### 5. 정제된 시간표 필터 검색 조회
- **`GET /v1/timetables`**
  - **Query Params**:
    - `school_code` (int, 필수)
    - `date` (date, 선택, `YYYY-MM-DD`)
    - `grade` (int, 선택, `1~3`)
    - `class_num` (int, 선택)
    - `weekday` (int, 선택, `1~5`)
  - **Response**: 필터 정렬 기준(날짜 -> 학년 -> 반 -> 교시)에 따라 정렬된 시간표 객체 목록 (`TimetableResponse[]`).

---

## ⏰ Dawn Sync Background Scheduler (자동 배치 업데이트)

서버가 실행되면 [scheduler.py](scheduler.py)에 설정된 백그라운드 스케줄러가 자동으로 실행됩니다.

- **실행 주기**: 매일 새벽 3시 0분 (Asia/Seoul 시간대 기준)
- **대상 선별 조건**: `last_synced_at`이 비어있거나, 마지막 동기화 완료 시점으로부터 **48시간(2일) 이상** 경과한 학교들만 자동 선별.
- **분산 업데이트 기법 (Random Delay)**:
  - 다수의 학교를 연속해서 동기화 요청 시 발생할 수 있는 IP 차단 예방 및 네트워크 트래픽 부하 분산을 위해, 동기화 루프가 돌 때마다 **`random.randint(5, 15)`** 만큼 대기 지연(sleep)을 둔 후 컴시간 API를 호출합니다.

---

## 🚀 How to Run & Verify

### 1. 로컬 개발 서버 구동
가상환경을 활성화한 후 Uvicorn 서버를 가동합니다.
```powershell
# 가상환경 활성화
.\.venv\Scripts\activate

# FastAPI 서버 실행
uvicorn main:app --reload
```
- 서버가 켜지면 터미널에 `[Scheduler] 🚀 백그라운드 스케줄러가 구동되었습니다...` 로그가 출력되며 백그라운드 스케줄러가 함께 활성화됩니다.
- 대화형 Swagger API 명세서는 **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)** 주소에서 접근할 수 있습니다.

### 2. 자체 검증 테스트 실행
- **DB 동작 및 관계형 가공 파싱 테스트**:
  ```bash
  python test_db.py
  ```
- **v1 API 라우팅 & 통합 테스트**:
  ```bash
  python test_api.py
  ```
- **스케줄러 48시간 조건부 필터 & 대기 딜레이 검증 테스트**:
  ```bash
  python test_scheduler.py
  ```
