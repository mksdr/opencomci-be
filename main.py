import datetime
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, APIRouter, Query
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from sqlalchemy.orm import Session

import models
import schemas
import crud
from database import engine, get_db
from crawler import search_comci_school
from scheduler import setup_scheduler, shutdown_scheduler

# ==========================================
# 어플리케이션 수명 주기 (Lifespan) 정의
# ==========================================
# - FastAPI 서버가 가동(Startup)될 때 데이터베이스 테이블을 검사/생성하고 백그라운드 스케줄러를 구동합니다.
# - 서버가 종료(Shutdown)될 때 동작 중인 스케줄러 백그라운드 스레드를 안전하게 반납합니다.
@asynccontextmanager
async def lifespan(app: FastAPI):
    # [Startup 시점 동작]
    models.Base.metadata.create_all(bind=engine)
    setup_scheduler()
    yield
    # [Shutdown 시점 동작]
    shutdown_scheduler()

app = FastAPI(
    title="컴시간 시간표 API 서비스",
    description="컴시간알리미 데이터를 실시간 크롤링하여 관계형 DB에 재가공 적재하고 최종 서빙하는 REST API 백엔드입니다.",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 1. '/v1' 라우터 선언
# - 모든 엔드포인트에 자동으로 '/v1' 접두사(prefix)가 붙습니다. (예: /v1/schools, /v1/timetables)
v1_router = APIRouter(prefix="/v1")


# ==========================================
# Route Group 1: 학교(Schools) 관리 및 동기화
# ==========================================

@v1_router.post("/schools", response_model=schemas.SchoolResponse, status_code=201)
def register_school(school: schemas.SchoolCreate, db: Session = Depends(get_db)):
    """
    데이터베이스에 새로운 학교 정보를 저장하고, 컴시간 API와 최초 동기화를 진행합니다.
    """
    existing_school = crud.get_school_by_code(db, school_code=school.school_code)
    if existing_school:
        # 이미 DB에 등록된 학교라면 성공으로 간주하고 반환하되,
        # 만약 한 번도 동기화된 적이 없는 상태라면 동기화를 시도해 줍니다.
        if not existing_school.last_synced_at:
            try:
                crud.sync_school_data(db, school_code=existing_school.school_code, week_index=1)
                db.refresh(existing_school)
            except Exception as e:
                import logging
                logging.error(f"기존 학교 {school.name} 최초 동기화 실패: {str(e)}")
        return existing_school
    new_school = crud.create_school(db, school_code=school.school_code, name=school.name, region=school.region)
    
    # 최초 등록 시 자동 동기화 시도 (에러 발생 시 로그를 남기지만 등록 자체는 성공으로 처리)
    try:
        crud.sync_school_data(db, school_code=new_school.school_code, week_index=1)
        db.refresh(new_school)
    except Exception as e:
        import logging
        logging.error(f"학교 {school.name} 최초 동기화 실패: {str(e)}")
        
    return new_school


@v1_router.get("/schools", response_model=List[schemas.SchoolResponse])
def get_registered_schools(db: Session = Depends(get_db)):
    """
    데이터베이스에 등록되어 있는 모든 학교 목록을 반환합니다.
    """
    return db.query(models.School).all()


@v1_router.get("/schools/search", response_model=List[schemas.SchoolBase])
def search_schools(query: str = Query(..., description="검색할 학교명 (예: 제일, 김포)")):
    """
    컴시간 알리미 서버를 통해 학교명을 검색하여 일치하는 학교 목록을 반환합니다.
    """
    if not query.strip():
        raise HTTPException(status_code=400, detail="검색어를 입력해주세요.")
    try:
        return search_comci_school(query)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"학교 검색 중 오류가 발생했습니다: {str(e)}"
        )


@v1_router.post("/schools/{school_code}/sync", response_model=schemas.SyncResponse)
def sync_school(
    school_code: int, 
    week_index: int = Query(1, ge=1, le=4, description="동기화할 주차 (1: 이번주, 2: 다음주...)"),
    db: Session = Depends(get_db)
):
    """
    지정한 학교 코드를 기준으로 컴시간 서버에서 실시간 데이터를 크롤링해 옵니다.
    그 후 교사/과목 마스터 갱신 및 주간 시간표 정보를 날짜별로 쪼개어 정제 적재합니다.
    """
    db_school = crud.get_school_by_code(db, school_code=school_code)
    if not db_school:
        raise HTTPException(
            status_code=404,
            detail=f"학교 코드 {school_code}에 해당하는 학교 정보가 DB에 존재하지 않습니다. 먼저 학교를 등록해주세요."
        )

    try:
        db_school, total_saved = crud.sync_school_data(db, school_code=school_code, week_index=week_index)
        
        # 등록된 교사수/과목수 확인을 위해 카운트 계산
        teachers_count = db.query(models.Teacher).filter(models.Teacher.school_code == school_code).count()
        subjects_count = db.query(models.Subject).filter(models.Subject.school_code == school_code).count()

        return schemas.SyncResponse(
            status="success",
            message=f"성공적으로 {db_school.name}의 시간표를 동기화했습니다.",
            school_code=school_code,
            school_name=db_school.name,
            synced_teachers_count=teachers_count,
            synced_subjects_count=subjects_count,
            synced_timetables_count=total_saved
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"컴시간 연동 동기화 중 서버 오류가 발생했습니다: {str(e)}"
        )


# ==========================================
# Route Group 2: 시간표(Timetables) 서빙
# ==========================================

@v1_router.get("/timetables", response_model=List[schemas.TimetableResponse])
def get_timetables(
    school_code: int = Query(..., description="조회하고자 하는 고유 학교 코드"),
    date: Optional[datetime.date] = Query(None, description="특정 대상 날짜 (YYYY-MM-DD)"),
    grade: Optional[int] = Query(None, ge=1, le=3, description="학년 (1~3)"),
    class_num: Optional[int] = Query(None, ge=1, description="반"),
    weekday: Optional[int] = Query(None, ge=1, le=5, description="요일 인덱스 (1:월 ~ 5:금)"),
    db: Session = Depends(get_db)
):
    """
    필터링 조건(학년, 반, 특정 날짜, 특정 요일)에 부합하는 정제된 시간표 목록을 조회합니다.
    """
    query = db.query(models.Timetable).filter(models.Timetable.school_code == school_code)

    if date:
        query = query.filter(models.Timetable.date == date)
    if grade:
        query = query.filter(models.Timetable.grade == grade)
    if class_num:
        query = query.filter(models.Timetable.class_num == class_num)
    if weekday:
        query = query.filter(models.Timetable.weekday == weekday)

    # 학년 -> 반 -> 교시 순으로 정렬하여 사용자 친화적으로 내보냅니다.
    return query.order_by(
        models.Timetable.date,
        models.Timetable.grade,
        models.Timetable.class_num,
        models.Timetable.period
    ).all()


# 2. FastAPI 메인 인스턴스에 라우터 등록
app.include_router(v1_router)

# 3. 루트 경로 (상태 확인 및 웰컴 페이지)
@app.get("/")
def read_root():
    return {
        "status": "healthy",
        "message": "Welcome to Comci Timetable BE Service. Check API documentation at /docs"
    }
