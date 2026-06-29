# 🏫 오픈 컴시 알리미 백엔드 (FastAPI) 셀프 호스팅 가이드

이 문서는 개인 서버(클라우드 VM, NAS, 라즈베리 파이 등)에서 오픈 컴시 알리미 백엔드 서비스를 직접 구축하고 상용 수준으로 안정적으로 실행하고자 하는 사용자를 위해 작성되었습니다.

---

## 📋 시스템 요구사항

- **OS**: Linux (Ubuntu 22.04 LTS 권장), macOS, Windows
- **Language**: Python 3.10 이상 (Python 3.11/3.12 권장)
- **Database**: SQLite (기본 내장, 별도 설치 불필요)

---

## ⚙️ 1단계: 로컬/VM 서버 배포 방법

### 1. 패키지 다운로드 및 가상환경 설정
서버의 원하는 경로로 프로젝트 파일을 배치한 후, 아래 명령어를 실행하여 독립된 Python 가상환경을 생성하고 활성화합니다.

```bash
# 가상환경 생성
python -m venv .venv

# 가상환경 활성화 (Linux / macOS)
source .venv/bin/activate

# 가상환경 활성화 (Windows PowerShell)
.\.venv\Scripts\Activate.ps1
```

### 2. 의존성 패키지 설치
활성화된 가상환경에 배포에 필요한 라이브러리들을 설치합니다.
```bash
pip install -r requirements.txt
```

### 3. API 서비스 실행 (Uvicorn)
백엔드 서비스를 실행하여 포트 `8000`으로 요청을 받기 시작합니다.
```bash
# 개발 모드 (자동 리로드 활성화)
uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# 프로덕션 모드 (멀티 워커 사용 권장)
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```
- 구동 후 **[http://서버IP:8000/docs](http://서버IP:8000/docs)** 에 접속하여 API Swagger 문서가 정상 노출되는지 확인합니다.

---

## ⚡ 2단계: 백그라운드 상시 구동 설정 (Systemd)

Linux 서버에서 쉘을 종료하더라도 백엔드 프로세스가 상시 켜져 있고, 서버 재부팅 시 자동으로 시작되도록 Systemd 서비스로 등록합니다.

### 1. 서비스 파일 생성
`/etc/systemd/system/comci-be.service` 경로에 서비스 파일을 작성합니다.
```ini
[Unit]
Description=Comci Timetable Backend Service
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/opencomci-be
ExecStart=/home/ubuntu/opencomci-be/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --workers 2
Restart=always

[Install]
WantedBy=multi-user.target
```
> [!NOTE]
> `User`, `WorkingDirectory`, `ExecStart` 경로는 사용자의 실제 서버 환경에 맞게 수정하여 사용하십시오.

### 2. 서비스 기동 및 등록
```bash
# systemd 데몬 재로드
sudo systemctl daemon-reload

# 서비스 시작
sudo systemctl start comci-be

# 서버 재부팅 시 자동 실행 등록
sudo systemctl enable comci-be

# 구동 상태 확인
sudo systemctl status comci-be
```

---

## 🐳 3단계: Docker를 이용한 컨테이너 배포 방법

더 간편하고 격리된 환경에서 구동하기 위해 Docker 컨테이너 배포를 권장합니다.

### 1. Dockerfile 작성
프로젝트 루트 디렉토리(`opencomci-be/`)에 `Dockerfile`을 생성하여 작성합니다.
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 2. 도커 이미지 빌드 및 컨테이너 실행
```bash
# 이미지 빌드
docker build -t comci-backend .

# 볼륨 바인딩(DB 보존용)을 적용하여 컨테이너 실행
docker run -d \
  -p 8000:8000 \
  -v /var/lib/comci-db:/app/comci.db \
  --name comci-backend-server \
  --restart always \
  comci-backend
```
> [!IMPORTANT]
> SQLite 데이터베이스의 영속성 유지를 위해 `-v` 옵션으로 호스트 디렉토리를 바인딩해 주어야 컨테이너가 재시작되어도 등록된 학교와 시간표 데이터가 초기화되지 않습니다.

---

## ⏰ 새벽 스케줄러 & 로그 관리

- **스케줄러 기능**: 백엔드는 가동과 동시에 APScheduler를 구동합니다. 매일 새벽 **3시 00분**에 DB에 등록된 모든 학교를 타격하여 최신 변경 시간표 데이터를 자동 업데이트합니다.
- **부하 분산**: 한 번에 수집 요청이 몰려 컴시간 서버에서 IP 차단이 발생하는 것을 피하기 위해, 학교당 **5~15초의 무작위 대기(Random Sleep)**가 적용되어 구동됩니다.
- **데이터베이스 백업**: 데이터가 누적되는 SQLite DB 파일(`comci.db`)은 주기적으로 백업 스크립트를 작성하여 복사해 두는 것을 권장합니다.
