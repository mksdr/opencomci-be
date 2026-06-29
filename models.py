from sqlalchemy import Column, Integer, String, Boolean, Date, ForeignKey, UniqueConstraint, BigInteger, DateTime
from sqlalchemy.orm import relationship
from database import Base

class School(Base):
    """
    1. schools (학교 정보 테이블)
    - school_code: 컴시간 사이트에서 사용되는 고유 학교 코드입니다 (예: 26203).
      이 값은 고유하므로(unique=True), 다른 테이블에서 외래 키(FK)로 직접 참조할 것입니다.
    """
    __tablename__ = "schools"

    id = Column(Integer, primary_key=True, index=True)
    school_code = Column(Integer, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    region = Column(String, nullable=False)
    last_synced_at = Column(DateTime, nullable=True)  # 마지막 동기화 시간 기록용 (스케줄링 주기 검사용)

    # 1:N 관계 정의 (relationship)
    # - cascade="all, delete-orphan": 학교 데이터가 삭제되면 연관된 교사, 과목, 시간표 정보도 자동으로 함께 삭제(종속 삭제)됩니다.
    teachers = relationship("Teacher", back_populates="school", cascade="all, delete-orphan")
    subjects = relationship("Subject", back_populates="school", cascade="all, delete-orphan")
    timetables = relationship("Timetable", back_populates="school", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<School(name={self.name}, code={self.school_code})>"


class Teacher(Base):
    """
    2. teachers (교사 마스터 데이터 테이블)
    - 학교(school_code)마다 교사의 로컬 인덱스(code_index)가 존재합니다.
    - 예: A학교의 3번 교사는 '홍길동', B학교의 3번 교사는 '이순신'일 수 있습니다.
    - 따라서 (school_code, code_index) 한 쌍은 반드시 고유(Unique)해야 합니다.
    """
    __tablename__ = "teachers"

    id = Column(Integer, primary_key=True, index=True)
    
    # 외래 키 설정: schools 테이블의 school_code 컬럼을 가리킵니다.
    school_code = Column(Integer, ForeignKey("schools.school_code", ondelete="CASCADE"), nullable=False)
    code_index = Column(Integer, nullable=False)  # 컴시간 데이터 상의 고유 인덱스 번호
    name = Column(String, nullable=False)

    # N:1 관계 설정: 상위 School 객체에 접근할 수 있게 해줍니다.
    school = relationship("School", back_populates="teachers")

    # 복합 유니크 제약조건 (UniqueConstraint): 특정 학교의 특정 인덱스 교사는 단 하나만 존재해야 합니다.
    __table_args__ = (
        UniqueConstraint("school_code", "code_index", name="uq_teacher_school_code_index"),
    )

    def __repr__(self):
        return f"<Teacher(name={self.name}, index={self.code_index}, school={self.school_code})>"


class Subject(Base):
    """
    3. subjects (과목 마스터 데이터 테이블)
    - 교사와 동일하게, 학교(school_code)별로 과목의 로컬 인덱스(code_index)가 정의됩니다.
    - (school_code, code_index) 쌍은 고유합니다.
    """
    __tablename__ = "subjects"

    id = Column(Integer, primary_key=True, index=True)
    school_code = Column(Integer, ForeignKey("schools.school_code", ondelete="CASCADE"), nullable=False)
    code_index = Column(Integer, nullable=False)  # 컴시간 데이터 상의 고유 인덱스 번호
    name = Column(String, nullable=False)

    # N:1 관계 설정
    school = relationship("School", back_populates="subjects")

    # 복합 유니크 제약조건
    __table_args__ = (
        UniqueConstraint("school_code", "code_index", name="uq_subject_school_code_index"),
    )

    def __repr__(self):
        return f"<Subject(name={self.name}, index={self.code_index}, school={self.school_code})>"


class Timetable(Base):
    """
    4. timetables (정제된 일일 시간표 데이터 테이블)
    - crawler.py가 파싱하여 반환한 일일 변동 시간표(자료147)를 기반으로 최종 데이터를 서빙하기 위해 정제하여 보관합니다.
    """
    __tablename__ = "timetables"

    # SQLite 호환성을 고려한 BigInteger 설정
    # - SQLite는 정밀한 64비트 정수를 INTEGER 타입으로 처리합니다.
    # - SQLAlchemy에서 BigInteger로 PK를 잡으면 SQLite에서 Auto-Increment 동작 시 타입 호환에 문제가 생길 수 있어, 
    #   SQLite일 때는 일반 Integer로 작동하게끔 `.with_variant(Integer, "sqlite")` 설정을 추가했습니다.
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, index=True)
    
    school_code = Column(Integer, ForeignKey("schools.school_code", ondelete="CASCADE"), nullable=False)
    date = Column(Date, nullable=False)                 # 수업이 진행되는 날짜 (예: 2026-06-29)
    grade = Column(Integer, nullable=False)             # 학년 (1~3)
    class_num = Column(Integer, nullable=False)         # 반
    weekday = Column(Integer, nullable=False)           # 요일 (1:월요일 ~ 5:금요일)
    period = Column(Integer, nullable=False)            # 교시 (1~8교시)
    
    # 과목과 교사 이름은 마스터 데이터의 인덱스로부터 디코딩된 문자열 값을 저장합니다.
    subject_name = Column(String, nullable=True)        # 자습, 단축수업 등으로 인해 비어있을 수도 있습니다.
    teacher_name = Column(String, nullable=True)
    
    is_changed = Column(Boolean, default=False, nullable=False)  # 기본 시간표에서 변경되었는지 여부

    school = relationship("School", back_populates="timetables")

    def __repr__(self):
        return f"<Timetable(school={self.school_code}, date={self.date}, {self.grade}학년 {self.class_num}반 {self.period}교시: {self.subject_name}/{self.teacher_name})>"
