from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict

# ==========================================
# 1. School (학교 정보) 스키마
# ==========================================

class SchoolBase(BaseModel):
    school_code: int
    name: str
    region: str

class SchoolCreate(SchoolBase):
    """
    학교를 수동으로 등록할 때 사용하는 요청(Request) 바디 스키마입니다.
    """
    pass

class SchoolResponse(SchoolBase):
    """
    학교 정보를 반환할 때 사용하는 응답(Response) 스키마입니다.
    데이터베이스에서 자동 생성된 primary key(id)가 포함됩니다.
    """
    id: int
    last_synced_at: Optional[datetime] = None

    # Pydantic v2: ORM 모델(SQLAlchemy 객체)을 Pydantic 객체로 바로 변환할 수 있도록 설정합니다.
    # 이전 Pydantic v1의 'orm_mode = True' 와 동일한 기능입니다.
    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 2. Teacher & Subject (교사 및 과목 마스터 데이터) 스키마
# ==========================================

class TeacherResponse(BaseModel):
    id: int
    school_code: int
    code_index: int
    name: str

    model_config = ConfigDict(from_attributes=True)


class SubjectResponse(BaseModel):
    id: int
    school_code: int
    code_index: int
    name: str

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 3. Timetable (정제된 시간표) 스키마
# ==========================================

class TimetableResponse(BaseModel):
    id: int
    school_code: int
    date: date
    grade: int
    class_num: int
    weekday: int
    period: int
    subject_name: Optional[str] = None
    teacher_name: Optional[str] = None
    is_changed: bool

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# 4. Sync (컴시간 동기화 결과) 스키마
# ==========================================

class SyncResponse(BaseModel):
    """
    특정 학교의 데이터를 컴시간 API에서 수집해 DB에 동기화한 결과를 보여주는 스키마입니다.
    """
    status: str
    message: str
    school_code: int
    school_name: str
    synced_teachers_count: int
    synced_subjects_count: int
    synced_timetables_count: int
