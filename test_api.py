import sys
from fastapi.testclient import TestClient
from main import app
from database import engine, Base

# Windows 터미널에서 UTF-8 인코딩으로 출력하여 한글 깨짐 및 에러를 예방합니다.
sys.stdout.reconfigure(encoding='utf-8')

# FastAPI Mock 클라이언트 초기화
client = TestClient(app)

def test_full_api_flow():
    # 1. 데이터베이스 테이블 리셋
    print("1. [테스트 준비] 데이터베이스 구조를 초기화합니다...")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    print("-> 데이터베이스 리셋 완료!")

    # 2. 학교 등록 API 테스트 (POST /v1/schools)
    print("\n2. [학교 등록 테스트] POST /v1/schools API를 호출합니다...")
    school_payload = {
        "school_code": 26203,
        "name": "컴시테스트고등학교",
        "region": "경기"
    }
    response = client.post("/v1/schools", json=school_payload)
    assert response.status_code == 201, f"Expected 201, got {response.status_code}"
    data = response.json()
    print(f"-> 학교 등록 성공 반환값: {data}")
    assert data["school_code"] == 26203
    assert data["name"] == "컴시테스트고등학교"
    assert "id" in data
    assert data["last_synced_at"] is not None, "학교 등록 시 자동 동기화가 수행되지 않았습니다."

    # 2-1. 중복 등록 테스트 (이미 존재하는 학교 코드 등록 시 에러 대신 201 성공 및 기존 정보 반환 검증)
    print("-> [중복 등록 검증] 이미 존재하는 학교 코드로 재등록 시도...")
    dup_response = client.post("/v1/schools", json=school_payload)
    assert dup_response.status_code == 201
    dup_data = dup_response.json()
    print(f"-> 중복 등록 성공 반환값: {dup_data}")
    assert dup_data["school_code"] == 26203
    assert dup_data["name"] == "컴시테스트고등학교"

    # 3. 학교 목록 조회 API 테스트 (GET /v1/schools)
    print("\n3. [학교 목록 조회 테스트] GET /v1/schools API를 호출합니다...")
    response = client.get("/v1/schools")
    assert response.status_code == 200
    schools_list = response.json()
    print(f"-> 등록 완료된 학교 수: {len(schools_list)}개")
    assert len(schools_list) == 1
    assert schools_list[0]["school_code"] == 26203

    # 4. 등록되지 않은 학교 동기화 예외 테스트
    print("\n4. [예외 검증] 등록되지 않은 학교(코드 99999) 동기화 시도...")
    not_found_response = client.post("/v1/schools/99999/sync")
    assert not_found_response.status_code == 404
    print(f"-> 404 Not Found 확인 성공! 메시지: {not_found_response.json()['detail']}")

    # 5. 학교 데이터 동기화 API 테스트 (POST /v1/schools/26203/sync)
    print("\n5. [데이터 동기화 테스트] POST /v1/schools/26203/sync API를 호출합니다...")
    response = client.post("/v1/schools/26203/sync")
    assert response.status_code == 200
    sync_result = response.json()
    print(f"-> 동기화 처리 성공 반환값: {sync_result}")
    assert sync_result["status"] == "success"
    assert sync_result["school_code"] == 26203
    assert sync_result["synced_timetables_count"] > 0
    print(f"-> 동기화 검증 성공! (적재된 수업 개수: {sync_result['synced_timetables_count']})")

    # 6. 시간표 조회 API 테스트 (GET /v1/timetables)
    print("\n6. [시간표 조회 테스트] GET /v1/timetables?school_code=26203&grade=1&class_num=1 API를 호출합니다...")
    response = client.get("/v1/timetables?school_code=26203&grade=1&class_num=1")
    assert response.status_code == 200
    timetables = response.json()
    print(f"-> 1학년 1반 시간표 조회 성공! (총 {len(timetables)}개 교시 조회됨)")
    assert len(timetables) > 0
    
    # 시간표 데이터 일부 출력 확인
    print("   [시간표 데이터 예시 (최대 5개)]:")
    for t in timetables[:5]:
        print(f"     - 날짜: {t['date']} | {t['grade']}학년 {t['class_num']}반 {t['period']}교시 | 과목: {t['subject_name']} (담당: {t['teacher_name']})")

    print("\n[성공] 모든 v1 API 기능의 단위 동작 및 통합 시나리오 테스트가 정상적으로 완료되었습니다!")

def test_school_search_api():
    print("\n7. [학교 검색 API 테스트] GET /v1/schools/search?query=제일 API를 호출합니다...")
    response = client.get("/v1/schools/search?query=제일")
    assert response.status_code == 200
    data = response.json()
    print(f"-> 검색 성공! 결과 개수: {len(data)}개")
    if len(data) > 0:
        print(f"-> 첫 번째 검색 결과: {data[0]}")
        assert "school_code" in data[0]
        assert "name" in data[0]
        assert "region" in data[0]
    else:
        print("-> Warning: 검색 결과가 0개입니다. (컴시간 서버 응답 없거나 검색어 없음)")

if __name__ == "__main__":
    test_full_api_flow()
    test_school_search_api()
