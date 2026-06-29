import datetime
from datetime import date
from sqlalchemy.orm import Session
import models
from crawler import fetch_raw_comci_data, parse_comci_data

# ==========================================
# 1. 학교(schools) 관련 CRUD 함수
# ==========================================

def get_school_by_code(db: Session, school_code: int):
    """
    고유 학교 코드를 사용하여 등록된 학교 정보를 조회합니다.
    """
    return db.query(models.School).filter(models.School.school_code == school_code).first()


def create_school(db: Session, school_code: int, name: str, region: str):
    """
    새로운 학교 정보를 DB에 등록합니다.
    """
    db_school = models.School(school_code=school_code, name=name, region=region)
    db.add(db_school)
    db.commit()
    db.refresh(db_school)
    return db_school


# ==========================================
# 2. 교사(teachers) & 과목(subjects) 마스터 데이터 동기화
# ==========================================

def sync_teachers_and_subjects(db: Session, school_code: int, teacher_list: list, subject_list: list):
    """
    컴시간 원본 데이터인 교사 리스트('자료446')와 과목 리스트('자료492')를 
    관계형 DB 스키마 규칙(Unique 제약 조건 등)에 맞춰 동기화합니다.
    
    * 중복 인서트 에러를 예방하기 위해, 데이터가 이미 존재할 경우 이름을 업데이트하고(UPSERT),
      존재하지 않을 경우 새로 삽입(Insert)합니다.
    """
    school = get_school_by_code(db, school_code)
    if not school:
        raise ValueError(f"학교 코드 {school_code}가 존재하지 않습니다. 먼저 학교를 등록해야 마스터 데이터를 저장할 수 있습니다.")

    # 2-1. 교사 마스터 데이터 동기화
    for idx, name in enumerate(teacher_list):
        # 컴시간 데이터 상의 빈 데이터나 None은 스킵
        if not name:
            continue
            
        name_str = str(name).strip()
        if name_str == "" or name_str == "0":
            continue
            
        cleaned_name = name_str  # 교사명에 포함된 마스킹 문자 등 그대로 유지
        
        # 이미 DB에 해당 학교의 동일 인덱스가 등록되어 있는지 확인
        existing_teacher = db.query(models.Teacher).filter(
            models.Teacher.school_code == school_code,
            models.Teacher.code_index == idx
        ).first()

        if existing_teacher:
            # 이름이 변경되었을 경우 최신 정보로 수정
            if existing_teacher.name != cleaned_name:
                existing_teacher.name = cleaned_name
        else:
            # 새로운 교사 정보 추가
            new_teacher = models.Teacher(school_code=school_code, code_index=idx, name=cleaned_name)
            db.add(new_teacher)

    # 2-2. 과목 마스터 데이터 동기화
    for idx, name in enumerate(subject_list):
        if not name:
            continue
            
        name_str = str(name).strip()
        if name_str == "" or name_str == "0":
            continue
            
        cleaned_name = name_str
        
        # 이미 DB에 해당 학교의 동일 인덱스가 등록되어 있는지 확인
        existing_subject = db.query(models.Subject).filter(
            models.Subject.school_code == school_code,
            models.Subject.code_index == idx
        ).first()

        if existing_subject:
            # 과목명이 바뀌었을 경우 업데이트
            if existing_subject.name != cleaned_name:
                existing_subject.name = cleaned_name
        else:
            new_subject = models.Subject(school_code=school_code, code_index=idx, name=cleaned_name)
            db.add(new_subject)

    db.commit()


# ==========================================
# 3. 시간표(timetables) 데이터 적재
# ==========================================

def save_timetable(db: Session, school_code: int, target_date: date, parsed_lessons: list):
    """
    컴시간 파싱 결과 리스트(parsed_lessons)를 받아 timetables 테이블에 적재합니다.
    
    * 멱등성(Idempotency) 보장 패턴:
      크롤러가 동일한 날짜의 데이터를 다시 수집하여 적재할 때, 데이터 중복 및 비정상 증식을 방지하기 위해
      해당 날짜 및 학교에 대응되는 기존 시간표를 먼저 전부 지우고(Delete) 새로 삽입(Insert)합니다.
    """
    # 3-1. 해당 학교의 해당 날짜 시간표 데이터 일괄 삭제
    db.query(models.Timetable).filter(
        models.Timetable.school_code == school_code,
        models.Timetable.date == target_date
    ).delete()

    # 3-2. 새 데이터를 Timetable ORM 모델 리스트로 변환
    db_lessons = []
    for lesson in parsed_lessons:
        # parsed_lessons는 crawler.py의 parse_comci_data 반환값(dict 리스트) 형태입니다.
        db_lesson = models.Timetable(
            school_code=school_code,
            date=target_date,
            grade=lesson["grade"],
            class_num=lesson["class_num"],
            weekday=lesson["weekday"],
            period=lesson["period"],
            subject_name=lesson["subject"],
            teacher_name=lesson["teacher"],
            is_changed=lesson["is_changed"]
        )
        db_lessons.append(db_lesson)

    # 3-3. 벌크 삽입(bulk_save_objects)을 통한 데이터 대량 저장 성능 향상
    if db_lessons:
        db.bulk_save_objects(db_lessons)
        
    db.commit()


# ==========================================
# 4. 컴시간 실시간 시간표 동기화 (서비스 계층)
# ==========================================

def sync_school_data(db: Session, school_code: int, week_index: int = 1):
    """
    지정한 학교 코드를 기준으로 컴시간 서버에서 실시간 데이터를 크롤링하고
    교사/과목 마스터 갱신 및 주간 시간표 정보를 적재합니다.
    """
    db_school = get_school_by_code(db, school_code=school_code)
    if not db_school:
        raise ValueError(f"학교 코드 {school_code}에 해당하는 학교 정보가 DB에 존재하지 않습니다.")

    # 1. crawler.py를 통한 컴시간 실시간 원본 데이터 획득
    raw_data = fetch_raw_comci_data(school_code=school_code, week_index=week_index)
    
    teacher_list = raw_data.get("자료446", [])
    subject_list = raw_data.get("자료492", [])

    # 2. 교사 및 과목 마스터 매핑 테이블 UPSERT 동기화
    sync_teachers_and_subjects(
        db, 
        school_code=school_code, 
        teacher_list=teacher_list, 
        subject_list=subject_list
    )

    # 3. 시간표 가공 파싱
    parsed_lessons = parse_comci_data(raw_data)

    # 4. 날짜 자동 계산 및 요일별 적재
    start_date_str = raw_data.get("시작일", "")
    try:
        base_date = datetime.datetime.strptime(start_date_str, "%Y-%m-%d").date()
    except Exception:
        # 시작일 정보가 유효하지 않을 경우, 이번 주 월요일로 대체 계산합니다.
        today = datetime.date.today()
        base_date = today - datetime.timedelta(days=today.weekday())

    total_saved = len(parsed_lessons)
    
    # 월요일(1)부터 금요일(5)까지 돌면서 각 요일의 실제 날짜로 묶어서 적재합니다.
    for weekday in range(1, 6):
        actual_date = base_date + datetime.timedelta(days=weekday - 1)
        lessons_for_day = [l for l in parsed_lessons if l["weekday"] == weekday]
        
        save_timetable(
            db, 
            school_code=school_code, 
            target_date=actual_date, 
            parsed_lessons=lessons_for_day
        )

    # 5. 동기화 성공 시간 업데이트 및 저장
    db_school.last_synced_at = datetime.datetime.now()
    db.commit()
    
    return db_school, total_saved

