import datetime
import sys
from database import engine, SessionLocal, Base
import models
import crud
from scheduler import sync_expired_schools_job

# Windows 터미널 한글 깨짐 방지
sys.stdout.reconfigure(encoding='utf-8')

def test_scheduler_flow():
    # 1. 데이터베이스 초기화 (테스트를 위해 비어있는 스키마 생성)
    print("1. [테스트 준비] 데이터베이스 구조를 초기화합니다...")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    print("-> 데이터베이스 리셋 완료!")

    db = SessionLocal()
    school_code = 26203
    try:
        # 2. 학교 등록 (last_synced_at = None, 최초 상태)
        print(f"\n2. [학교 등록] 동기화 이력이 없는 학교 정보를 등록합니다. (코드: {school_code})")
        school = crud.create_school(db, school_code=school_code, name="스케줄러테스트고교", region="경기")
        assert school.last_synced_at is None
        print(f"-> 학교 정보 생성 완료 (마지막 동기화 시각: {school.last_synced_at})")

        # 3. 첫 번째 배치 작업 실행 (last_synced_at이 None이므로 동기화 대상에 포함되어야 함)
        print("\n3. [첫 번째 배치 실행] sync_expired_schools_job을 호출합니다 (최초 동기화)...")
        # APScheduler의 Job 동작을 직접 수동 호출하여 쿼리 필터 및 실행 흐름을 검증합니다.
        sync_expired_schools_job()
        
        # 반영 결과 확인
        db.refresh(school)
        print(f"-> 첫 번째 배치 완료 후 last_synced_at: {school.last_synced_at}")
        assert school.last_synced_at is not None, "동기화 완료 후 last_synced_at에 시각 정보가 기록되어야 합니다."
        
        # 4. 두 번째 배치 작업 실행 (최근 동기화 되었으므로 제외되어야 함)
        print("\n4. [두 번째 배치 실행] sync_expired_schools_job을 다시 호출합니다 (건너뛰기 검증)...")
        # 48시간 이내이므로 Skip되어야 하며, 컴시간 API 요청 딜레이(최소 5초)가 발생하지 않고 빠르게 끝나야 합니다.
        start_time = datetime.datetime.now()
        sync_expired_schools_job()
        end_time = datetime.datetime.now()
        
        duration = (end_time - start_time).total_seconds()
        print(f"-> 두 번째 배치 처리 소요시간: {duration:.2f}초")
        
        # 딜레이(최소 5초)가 적용되지 않고 제외되어 바로 끝났다면 3초 미만이어야 합니다.
        assert duration < 3.0, "최근 업데이트된 학교가 제외되지 않아 불필요한 대기 지연(time.sleep)이 발생했습니다."
        print("-> 최근 업데이트 학교 제외 및 건너뛰기 성공! (대기 딜레이 없이 조기 종료됨)")

        # 5. 과거 시점으로 변경하여 업데이트 재트리거 조건 만족
        print("\n5. [과거 시점 변경] last_synced_at 시점을 3일 전(72시간 전)으로 강제 수정합니다...")
        school.last_synced_at = datetime.datetime.now() - datetime.timedelta(hours=72)
        db.commit()
        db.refresh(school)
        print(f"-> 수정된 last_synced_at: {school.last_synced_at}")

        # 6. 세 번째 배치 작업 실행 (이틀 경과로 인해 다시 업데이트 대상에 포함되어야 함)
        print("\n6. [세 번째 배치 실행] sync_expired_schools_job을 다시 호출합니다 (재동기화 검증)...")
        start_time = datetime.datetime.now()
        sync_expired_schools_job()
        end_time = datetime.datetime.now()
        
        db.refresh(school)
        duration = (end_time - start_time).total_seconds()
        print(f"-> 세 번째 배치 처리 소요시간: {duration:.2f}초")
        print(f"-> 세 번째 배치 완료 후 last_synced_at: {school.last_synced_at}")
        
        # 딜레이(최소 5초)가 트리거되어 실행 완료되었는지 검사합니다.
        assert duration >= 5.0, "이틀 이상 경과한 학교임에도 배치 업데이트에서 누락되었습니다."
        assert (datetime.datetime.now() - school.last_synced_at).total_seconds() < 10, "last_synced_at이 최신 시각으로 갱신되지 않았습니다."
        print("-> 이틀 경과한 학교에 대한 재동기화 성공!")

        print("\n[성공] 정기 백그라운드 업데이트 스케줄러의 대상 필터링 및 딜레이 분산 로직이 정상 작동합니다!")

    finally:
        db.close()
        print("데이터베이스 세션을 닫았습니다.")

if __name__ == "__main__":
    test_scheduler_flow()
