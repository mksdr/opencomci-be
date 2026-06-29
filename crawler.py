import base64
import requests

def fetch_raw_comci_data(school_code: int, week_index: int = 1):
    """
    컴시간 서버에 인코딩된 쿼리를 날려 원본 raw JSON 데이터를 받아옵니다.
    """
    # 1. 컴시간 규칙에 맞는 암호화 키 생성 (73629_학교코드_0_주차)
    raw_string = f"73629_{school_code}_0_{week_index}"
    
    # 2. Base64 인코딩 수행
    base64_bytes = base64.b64encode(raw_string.encode('utf-8'))
    encoded_query = base64_bytes.decode('utf-8')
    
    # 3. HTTP 요청 헤더 설정 (EUC-KR 디코딩 및 프라이빗 우회)
    url = f"http://comci.net:4082/36179?{encoded_query}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "http://comci.net:4082/st"
    }
    
    response = requests.get(url, headers=headers)
    # 4. 올바른 디코딩을 위해 자동 감지된 인코딩 설정
    response.encoding = response.apparent_encoding
    
    # 5. 컴시간 응답 버퍼 뒤에 채워진 Null 바이트(\x00) 및 공백 제거
    cleaned_text = response.text.strip('\x00').strip()
    
    import json
    return json.loads(cleaned_text)


def fetch_comci_timetable(school_code: int, week_index: int = 1):
    """
    학교 코드와 주차를 기준으로 컴시간 시간표를 요청하고, 파싱된 변동 시간표 정보를 리스트로 반환합니다.
    """
    data = fetch_raw_comci_data(school_code, week_index)
    return parse_comci_data(data)


def get_m_time(sb: int, sep_value: int):
    if sep_value == 100:
        return ""
    t = sb // sep_value
    if 1 <= t <= 26:
        return chr(t + 64) + "_"
    return ""


def get_simul_group_code(data: dict, grade: int, class_num: int, subject_idx: int, weekday: int, period: int):
    sep_value = data.get("분리", 100)
    simul_group = data.get("동시그룹", [])
    if not isinstance(simul_group, list) or len(simul_group) == 0:
        return ""
        
    try:
        group_count = simul_group[0][0]
        for i in range(1, group_count + 1):
            group_data = simul_group[i]
            elem_count = group_data[0]
            
            for k in [1, 2]:
                ck = 0
                for j in range(1, elem_count + 1):
                    val = group_data[j]
                    subject4 = val // 1000
                    group2 = subject4 // 1000
                    subject2 = subject4 - group2 * 1000
                    teacher = group2 // 100
                    group = group2 - teacher * 100
                    
                    school_class = val - subject4 * 1000
                    grade2 = school_class // 100
                    class2 = school_class - grade2 * 100
                    
                    # daily_timetable
                    daily_timetable = data.get("자료147", [])
                    cell_val = 0
                    try:
                        cell_val = daily_timetable[grade2][class2][weekday][period]
                    except Exception:
                        pass
                        
                    val_str = str(cell_val).strip()
                    if val_str.startswith(">"):
                        val_str = val_str[1:]
                    
                    if val_str.isdigit():
                        cell_num = int(val_str)
                    else:
                        cell_num = 0
                        
                    subject3 = cell_num // 1000
                    teacher2 = cell_num % 1000
                    
                    subject3_idx = subject3 % sep_value
                    
                    if k == 1:
                        if not (subject2 == subject3_idx and teacher == teacher2):
                            ck = 0
                            break
                        if grade == grade2 and class_num == class2 and subject_idx == subject2 and teacher == teacher2 and group > 0:
                            ck = 1
                    else:
                        if not (subject2 == subject3_idx):
                            ck = 0
                            break
                        if grade == grade2 and class_num == class2 and subject_idx == subject2 and group > 0:
                            ck = 1
                if ck == 1:
                    n2 = group + 64
                    return chr(n2) + "_"
    except Exception:
        pass
    return ""


def parse_comci_data(data: dict):
    """
    컴시간알리미의 모든 예외 케이스(메타데이터 인덱스, '>' 변경 접두사, 가변 분리 상수)를
    완벽하게 처리하여 관계형 DB 적재에 최적화된 리스트로 반환하는 파서 함수입니다.
    """
    teacher_list = data.get("자료446", [])
    subject_list = data.get("자료492", [])
    daily_timetable = data.get("자료147", [])  # 실제 변동 일일 시간표
    sep_value = data.get("분리", 100)          # 가변 분리 변수 (기본값 100, Case 3은 1000)
    
    if not daily_timetable:
        return []
        
    parsed_result = []
    
    # [1] 0번째 인덱스의 메타데이터 크기를 기준으로 안전하게 1-based 루프 수행
    num_grades = daily_timetable[0]  # 보통 3 (학년 수)
    for grade in range(1, num_grades + 1):
        grade_data = daily_timetable[grade]
        num_classes = grade_data[0]   # 해당 학년의 반 수 (예: 12반까지 존재)
        
        for class_num in range(1, num_classes + 1):
            class_data = grade_data[class_num]
            num_weekdays = class_data[0]  # 요일 수 (보통 5)
            
            for weekday in range(1, num_weekdays + 1):
                weekday_data = class_data[weekday]
                num_periods = weekday_data[0]  # 요일별 총 교시 수 (6 또는 7교시 등)
                
                for period in range(1, num_periods + 1):
                    cell_value = weekday_data[period]
                    
                    # 빈 교시 및 공백 데이터 무시
                    if cell_value == 0 or cell_value == "0" or cell_value is None:
                        continue
                        
                    # [2] 변경 알림 접두사(>) 문자열 예외 처리
                    val_str = str(cell_value).strip()
                    is_changed = False
                    
                    if val_str.startswith(">"):
                        is_changed = True
                        val_str = val_str[1:]  # '>' 기호 제거 후 순수 숫자 문자열만 추출
                        
                    if not val_str.isdigit() or val_str == "0":
                        continue
                        
                    num_value = int(val_str)
                    
                    # [3] 수학적 복호화 메커니즘 (뒤의 3자리는 항상 교사 고유 인덱스)
                    teacher_idx = num_value % 1000
                    subject_base = num_value // 1000
                    subject_idx = subject_base % sep_value  # 동적 '분리' 상수를 적용한 과목 추출
                    
                    try:
                        # 인덱스 오버플로우 방지 안전 장치
                        teacher_name = teacher_list[teacher_idx] if teacher_idx < len(teacher_list) else ""
                        subject_name = subject_list[subject_idx] if subject_idx < len(subject_list) else ""
                        
                        # 이동수업/분반 접두사(A_, B_ 등) 복원
                        m2 = ""
                        tt = get_m_time(subject_base, sep_value)
                        if tt != "":
                            m2 = tt
                        else:
                            m2 = get_simul_group_code(data, grade, class_num, subject_idx, weekday, period)
                        
                        full_subject_name = m2 + subject_name
                        
                        # 의미 있는 수업 데이터가 존재할 때만 결과 리스트에 추가
                        if teacher_name or full_subject_name:
                            parsed_result.append({
                                "grade": grade,
                                "class_num": class_num,
                                "weekday": weekday,    # 1:월, 2:화, 3:수, 4:목, 5:금
                                "period": period,       # 교시 (1~7교시 등)
                                "subject": full_subject_name,
                                "teacher": teacher_name,
                                "is_changed": is_changed  # 변동된 수업 여부 (True/False) -> DB화에 유용
                            })
                    except Exception:
                        continue
                        
    return parsed_result


def search_comci_school(keyword: str):
    """
    컴시간 서버에서 학교명을 검색하여 학교 목록을 가져옵니다.
    """
    import urllib.parse
    encoded_keyword = urllib.parse.quote(keyword.encode('euc-kr'))
    query = f"17384l{encoded_keyword}"
    url = f"http://comci.net:4082/36179?{query}"
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "http://comci.net:4082/st"
    }
    
    response = requests.get(url, headers=headers)
    response.encoding = 'utf-8'
    
    cleaned_text = response.text.strip('\x00').strip()
    if not cleaned_text:
        return []
        
    import json
    data = json.loads(cleaned_text)
    raw_schools = data.get("학교검색", [])
    
    result = []
    for item in raw_schools:
        # item 형식: [상수(예: 24966), "지역", "학교명", 학교코드]
        # 학교코드가 0인 경우는 "알림" 등 안내문구이므로 제외
        if len(item) >= 4 and item[3] != 0:
            result.append({
                "school_code": item[3],
                "name": item[2],
                "region": item[1]
            })
    return result