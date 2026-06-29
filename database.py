from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# 1. SQLite 데이터베이스 파일 경로 설정
# './comci.db'는 현재 디렉터리에 comci.db 파일을 생성하겠다는 의미입니다.
SQLALCHEMY_DATABASE_URL = "sqlite:///./comci.db"

# 2. SQLAlchemy 엔진 생성
# - SQLite는 기본적으로 하나의 스레드에서만 접근을 제어하려고 시도합니다.
# - 하지만 FastAPI와 같이 비동기(Asynchronous)로 여러 요청을 병렬 처리하는 환경에서는
#   스레드 안전 제약을 우회하기 위해 `check_same_thread=False` 옵션을 추가합니다.
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

# 3. 데이터베이스 세션 팩토리(SessionLocal) 생성
# - 데이터베이스와의 연결을 맺고 쿼리를 수행할 세션(Session) 객체를 생성하는 팩토리 클래스입니다.
# - autocommit=False: 명시적으로 commit()을 호출할 때만 DB에 반영되도록 트랜잭션을 수동 제어합니다.
# - autoflush=False: 쿼리를 날릴 때 임시 데이터를 자동으로 DB에 보내는 동작을 방지합니다.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# 4. ORM 모델 작성을 위한 Base 선언
# - 모든 테이블 모델 객체(models.py의 클래스들)는 이 Base 클래스를 상속받아야 합니다.
# - Base를 통해 데이터베이스 테이블과의 매핑 관계를 추적할 수 있습니다.
Base = declarative_base()

# 5. DB 세션을 안전하게 반환받고 반납하는 의존성 주입(Dependency)용 헬퍼 함수
# - 요청이 오면 세션을 열어 제공(yield)하고, 요청 처리가 끝나면 자동으로 close()되도록 보장합니다.
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
