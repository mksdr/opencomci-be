import datetime
import random
import time
import sys
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from database import SessionLocal
import models
import crud

# Windows 터미널에서 한글이 깨지지 않고 로그가 정상 출력되도록 설정합니다.
sys.stdout.reconfigure(encoding='utf-8')

# 1. 백그라운드 스케줄러 인스턴스 생성
# - 서울 시간대(Asia/Seoul)를 기준으로 설정하여 의도한 로컬 시간에 정확히 동작하도록 합니다.
scheduler = BackgroundScheduler(timezone="Asia/Seoul")

def sync_expired_schools_job():
    """
    스케줄러에 의해 주기적으로 실행될 동기화 배치 Job입니다.
    - DB를 조회하여 마지막 업데이트(last_synced_at) 이후 48시간(2일)이 지났거나,
      한 번도 동기화된 적이 없는 학교를 선별합니다.
    - 선별된 학교를 새벽 시간대에 분산 처리하기 위해 각 크롤링 루프 사이에 랜덤 딜레이를 부여합니다.
    """
    print(f"\n[Scheduler] ⏰ 자동 업데이트 백그라운드 배치 작업 시작 (시간: {datetime.datetime.now()})")
    
    db: Session = SessionLocal()
    try:
        now = datetime.datetime.now()
        # 48시간(2일) 전의 기준 시각 계산
        threshold_time = now - datetime.timedelta(hours=48)

        # last_synced_at이 비어있거나, 48시간 이상 지난 학교들을 조회
        expired_schools = db.query(models.School).filter(
            (models.School.last_synced_at == None) | 
            (models.School.last_synced_at <= threshold_time)
        ).all()

        print(f"[Scheduler] 오늘 동기화 대상 학교: 총 {len(expired_schools)}개")

        for school in expired_schools:
            print(f"[Scheduler] 학교 코드 {school.school_code} ({school.name}) 업데이트 진행 중...")
            
            # ============================================================
            # 분산 크롤링을 위한 랜덤 대기(Random Delay) 기법 적용
            # - 여러 학교 요청이 한꺼번에 컴시간 서버에 쏠려 차단되는 현상을 방지합니다.
            # - 5초에서 15초 사이의 랜덤한 시간만큼 쉬어준 후 요청을 보냅니다.
            # ============================================================
            delay = random.randint(5, 15)
            print(f"[Scheduler] 컴시간 API 부하 분산을 위해 {delay}초간 대기합니다...")
            time.sleep(delay)

            try:
                # crud에 정의된 단일 동기화 서비스를 호출합니다 (week_index=1).
                crud.sync_school_data(db, school_code=school.school_code, week_index=1)
                print(f"[Scheduler] 학교 코드 {school.school_code} ({school.name}) 동기화 성공!")

            except Exception as school_err:
                # 특정 한 학교의 크롤링이나 적재가 실패하더라도 전체 스케줄러가 뻗지 않도록 
                # 롤백 처리 후 다음 학교로 처리를 이어갑니다.
                db.rollback()
                print(f"[Scheduler] [오류] 학교 코드 {school.school_code} 동기화 중 에러 발생: {school_err}")

        print("[Scheduler] ⏰ 자동 업데이트 백그라운드 배치 작업 완료.")

    except Exception as job_err:
        print(f"[Scheduler] [오류] 배치 처리 작업 실패: {job_err}")
    finally:
        db.close()


def setup_scheduler():
    """
    FastAPI 어플리케이션 구동(Lifespan 시작) 시 스케줄러를 등록하고 켭니다.
    """
    # 하루에 한 번 새벽 3시 0분에 실행하도록 크론(Cron) 작업 등록
    # (일명 "새벽 배치" 작업 구조)
    scheduler.add_job(
        sync_expired_schools_job,
        trigger="cron",
        hour=3,
        minute=0,
        id="comci_daily_sync_job",
        replace_existing=True
    )
    
    # 스케줄러 백그라운드 스레드 시작
    scheduler.start()
    print("[Scheduler] 🚀 백그라운드 스케줄러가 구동되었습니다. (매일 새벽 3시 자동 정기 업데이트)")


def shutdown_scheduler():
    """
    FastAPI 어플리케이션 종료(Lifespan 끝) 시 백그라운드 스레드를 안전하게 반납합니다.
    """
    if scheduler.running:
        scheduler.shutdown()
        print("[Scheduler] 🛑 백그라운드 스케줄러가 정상적으로 해제되었습니다.")
