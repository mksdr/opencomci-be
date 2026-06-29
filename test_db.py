import datetime
import sys
from database import engine, SessionLocal, Base
from crawler import fetch_raw_comci_data, parse_comci_data
import crud
import models

# Windows 터미널에서 한글 및 이모지 출력 시 인코딩 오류가 발생하지 않도록 UTF-8로 강제 재구성합니다.
sys.stdout.reconfigure(encoding='utf-8')


def main():
    # 1. 데이터베이스 스키마 초기화 (기존 데이터가 있다면 초기화하고 재생성)
    print("1. [DB 초기화] 기존 테이블이 있다면 삭제하고 새로운 스키마를 생성합니다...")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    print("-> 데이터베이스 테이블 구조 생성 완료!")

    # 데이터베이스 세션 획득
    db = SessionLocal()
    try:
        # 2. 테스트용 학교 생성
        school_code = 26203
        print(f"\n2. [학교 데이터 생성] 테스트용 학교 정보를 DB에 등록합니다. (코드: {school_code})")
        school = crud.create_school(db, school_code=school_code, name="컴시테스트고등학교", region="경기")
        print(f"-> 학교 정보 저장 성공: {school}")

        # 3. 컴시간 실서버로부터 Raw 데이터 받아오기
        print(f"\n3. [컴시간 API 호출] 학교 코드 {school_code}의 Raw 데이터를 조회합니다...")
        try:
            raw_data = fetch_raw_comci_data(school_code=school_code, week_index=1)
            print("-> Raw JSON 데이터 수신 성공!")
            
            # 4. 교사 및 과목 마스터 데이터 동기화
            # - 컴시간 JSON에서 '자료446'은 교사 목록, '자료492'는 과목 목록을 나타냅니다.
            teachers = raw_data.get("자료446", [])
            subjects = raw_data.get("자료492", [])
            print(f"-> 수신된 원본 데이터 정보 - 등록 교사 수: {len(teachers)}명, 등록 과목 수: {len(subjects)}개")
            
            print("\n4. [마스터 데이터 동기화] 교사 및 과목 목록을 DB 테이블에 UPSERT 동기화합니다...")
            crud.sync_teachers_and_subjects(db, school_code=school_code, teacher_list=teachers, subject_list=subjects)
            print("-> 교사/과목 동기화 성공!")

            # 5. 시간표 데이터 파싱 및 저장
            print("\n5. [시간표 데이터 적재] 컴시간 일일 시간표 데이터를 파싱하여 DB에 저장합니다...")
            parsed_lessons = parse_comci_data(raw_data)
            
            # 테스트 목적으로 오늘의 날짜를 할당하여 저장합니다.
            today = datetime.date.today()
            crud.save_timetable(db, school_code=school_code, target_date=today, parsed_lessons=parsed_lessons)
            print(f"-> 시간표 적재 완료! (총 {len(parsed_lessons)}개의 개별 수업 정보 저장)")

            # 6. 데이터베이스 검증 쿼리 수행
            print("\n6. [데이터베이스 정합성 검증] DB에 저장된 데이터를 다시 조회하여 확인합니다.")
            
            # 6-1. 학교 정보 검증
            db_school = crud.get_school_by_code(db, school_code)
            print(f"   [School Table] {db_school.name} ({db_school.region})")
            
            # 6-2. 교사 마스터 데이터 검증 (상위 5명만 출력)
            db_teachers = db.query(models.Teacher).filter(models.Teacher.school_code == school_code).limit(5).all()
            print("   [Teacher Table - 일부]:", [f"{t.code_index}번:{t.name}" for t in db_teachers])

            # 6-3. 과목 마스터 데이터 검증 (상위 5명만 출력)
            db_subjects = db.query(models.Subject).filter(models.Subject.school_code == school_code).limit(5).all()
            print("   [Subject Table - 일부]:", [f"{s.code_index}과목:{s.name}" for s in db_subjects])

            # 6-4. 시간표 데이터 검증 (상위 5개 수업 세션만 출력)
            db_timetables = db.query(models.Timetable).filter(
                models.Timetable.school_code == school_code,
                models.Timetable.date == today
            ).limit(5).all()
            print("   [Timetable Table - 일부 수업 내역]:")
            for t in db_timetables:
                print(f"     - {t.grade}학년 {t.class_num}반 {t.period}교시: {t.subject_name} (담당: {t.teacher_name}) [변동여부: {t.is_changed}]")

        except Exception as e:
            print(f"[오류] 컴시간 데이터 API 연동 및 DB 적재 프로세스 실패: {e}")
            import traceback
            traceback.print_exc()

    finally:
        db.close()
        print("\n데이터베이스 세션을 정상적으로 닫았습니다.")

if __name__ == "__main__":
    main()
