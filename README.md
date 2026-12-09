# 🍊 제주 맛집 관리 웹 응용시스템

TiDB Cloud(MySQL 호환)와 Streamlit으로 구현한 제3정규형(3NF) 기반 제주 맛집 · 리뷰 관리 웹 애플리케이션입니다.

## 주요 기능

1. **맛집 검색 · 상세 조회**
   - 키워드 검색(상호명, 주소, 대표 메뉴, 소개) 및 카테고리 필터
   - 최신순, 평점 높은순, 리뷰 많은순, 상호명순 정렬
   - `JOIN` 쿼리를 활용한 맛집 상세 정보 및 연결 리뷰 목록 조회
2. **맛집 등록**
   - 카테고리 선택, 필수값/공백/글자 수/전화번호 형식 검증
3. **맛집 수정**
   - 기존 맛집 선택 시 현재 값이 채워진 수정 폼 제공 및 입력 검증
4. **맛집 삭제**
   - 연결된 리뷰 수 안내 및 2단계 삭제 확인 버튼(`삭제 요청` → `예, 영구 삭제합니다`)
5. **자동 DB 초기화**
   - 최초 실행 시 테이블이 없으면 `schema.sql`과 `seed.sql`을 자동 실행해 테이블과 제주 샘플 데이터(카테고리 5건, 맛집 12건, 리뷰 15건)를 생성합니다.

## 프로젝트 구조

```text
jeju-matjip/
├── app.py                  # Streamlit 웹 UI (한국어)
├── db.py                   # TiDB Cloud SSL 연결, 자동 초기화, CRUD 및 JOIN 쿼리
├── schema.sql              # 3NF 테이블 생성 DDL
├── seed.sql                # 제주 맛집 샘플 데이터 INSERT 문
├── secrets.toml.example    # DB 접속 설정 예시 파일
├── requirements.txt        # Python 패키지 목록
├── .gitignore              # .streamlit/secrets.toml 제외 설정
└── README.md               # 실행 안내 문서
```

## 실행 방법

### 1. 가상환경 생성 및 패키지 설치

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows(PowerShell): .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. `.streamlit/secrets.toml` 설정

`secrets.toml.example` 파일을 `.streamlit/secrets.toml`로 복사한 뒤 TiDB Cloud 콘솔의 연결 정보를 입력합니다.

```bash
mkdir -p .streamlit
cp secrets.toml.example .streamlit/secrets.toml
```

`.streamlit/secrets.toml` 예시:

```toml
[tidb]
host = "gateway01.ap-northeast-1.prod.aws.tidbcloud.com"
port = "4000"
user = "your_tidb_user"
password = "your_tidb_password"
database = "jeju_matjip"
ssl_ca = ""
```

> **참고**: `ssl_ca`를 비워 두면 `certifi`의 기본 루트 인증서를 사용해 TiDB Cloud SSL/TLS 검증을 자동으로 수행합니다. `port`를 비워 두면 기본값 `4000`이 적용됩니다.

### 3. 앱 실행

```bash
streamlit run app.py
```

브라우저에서 앱이 열리면 자동으로 TiDB Cloud에 연결해 테이블 존재 여부를 확인하고, 없을 경우 `schema.sql` 및 `seed.sql`을 실행합니다.
