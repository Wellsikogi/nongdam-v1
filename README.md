# 특화 농담 — 포트폴리오 반출 검토 후보 (승인 전)

이 폴더는 2026-11-20 로컬 작업본에서 선별·정제한 소스 후보이다. 사무국 승인·팀 공동 공개 동의·제공 스켈레톤 대조는 미완료이며, 아직 GitLab/GitHub에 업로드하지 않았다. 기존 저장소의 최종 배포본이나 동작이 완전히 재현된 패키지라고 주장하지 않는다.

원본 기준 커밋은 `7a82b361e3bf07579c018f177358a07f07989473`이고, 기존 미커밋 작업을 포함한 사본이다. 로컬 실습 자료 ai-special-skeleton·15th-ai2의 선별110파일/코드230단위를 대조했으나, 제공 원본 전체 범위와 공식 산정 기준이 미확정이라 20% 비율은 산정하지 않았다. 특화와 자율은 연속 개발 프로젝트이며 공통 코드를 각각 독립 창작한 것으로 설명하지 않는다.

## 포함한 구현

- `data-infra/`: 수집기·데이터 처리 함수·Spark 잡·Airflow DAG·검증/게시 도구 및 테스트. 이 후보를 실행해 운영 API를 호출하거나 공식 저장소에 게시하지 않는다.
- `catboost_price_forecaster/`: 로컬 사본에 있는 학습·예측·특성 구성 코드와 테스트. 원천/학습 데이터·학습 산출물·모델 가중치는 미포함.
- `backend/`: Java/Spring 서비스·테스트·스키마 정의. 회원/게시글/가격/레시피 데이터 seed와 데이터별 패치 SQL은 제외.
- `frontend/`: React/TypeScript 화면·API 클라이언트. 기존 화면 이미지를 유지하고 폰트 출처를 ASSET_SOURCES.md에 기재. 합성 가격 생성 예제는 남기되 게시글·레시피 등 내용 예제는 빈 목록으로 대체했다.
- `ai-server/`: 이 로컬 버전에는 Dockerfile과 requirements만 있고 `main.py`가 없다. 독립 FastAPI 서버가 완성돼 있다고 해석하지 않는다.

소스와 직접 작성된 분류/정책 참조 CSV는 심사 대상으로 남긴다. 외부에서 생성된 대용량 원산지 매핑·거래 기반 가중치·원본 데이터는 포함하지 않는다. `auction_price_exclusions.csv`가 있는 자율 후보는 실제 거래 식별 행 대신 헤더만 있는 양식이다. **이 후보를 운영에 그대로 배포하면 안 된다.** 참고 데이터와 데이터 seed를 제외했으므로 기존 운영 화면과 모든 테스트를 그대로 재현하는 패키지가 아니다.

## 실제 실행한 로컬 검증

- Node 24 별도 시험 복사본에서 `npm ci --ignore-scripts --no-audit --no-fund` 후 프론트 타입 검사·Vite 빌드 통과.
- 아래 대표 단위 테스트 11개 통과. 원본 Python 경로·캐시와 분리한 pytest 설정을 사용했고 실제 API·서버·Spark를 실행하지 않았다.
- Python 전체 소스 구문 검사 통과. 제한된 비밀/키 패턴 점검과 원본 값 정확 일치 점검 결과는 검토 자료에 기록.
- Java 25 환경 부재로 백엔드 테스트 미실행. Spark·Airflow 런타임·학습/추론·실제 수집/DB/API·전체 시스템 기동은 미검증.

```sh
cd frontend
npm ci
npm run build
npm run dev
```

데이터 쪽 Python 요구 패키지는 `data-infra/requirements/`를 따른다. 검증 환경은 Python 3.13이며 프로젝트별 실제 운영 버전은 별도 확인해야 한다. 독립 가상환경을 만들어 대표 테스트를 실행할 수 있다.

```sh
cd data-infra
python -m pip install -r requirements/dev.txt -r requirements/collector.txt tzdata
python -m pytest -c pytest.ini -q tests/unit/test_raw_bundle.py tests/unit/test_auction_api_keys.py tests/unit/test_price_calendar.py --basetemp=.pytest-tmp
```

Spark·외부 원산지 참조가 필요한 테스트는 위 목록에 넣지 않았다. 제외한 원본을 임의로 다시 담거나 테스트 기대값을 낮춰 통과시키지 않았다.

## 환경과 이용조건

실제 `.env`, 키, 운영 주소, 운영 Compose/CI, 원본 README/인수인계/포팅 문서, DB dump, 수집/크롤링 결과, 모델, 설치 의존성, Git 이력은 미포함이다. `.env.example`에는 변수 이름만 둔다. AI/외부 API를 사용하려면 본인이 발급받은 자격값과 사용 권한을 준비해야 한다.

`PROVENANCE.md`와 `DEPENDENCIES.json`을 확인한다. Gradle wrapper JAR는 동봉 Apache 2.0 라이선스와 스크립트 고지를 보존했다. 팀 코드 전체에 새 오픈소스 라이선스를 부여하지 않았고, 개별 의존성의 라이선스 검토가 전부 끝난 것도 아니다.


체크리스트 재점검: `THIRD_PARTY_SOURCES.md`·`THIRD_PARTY_SOURCES.json`에 출처 선언을 보완했다. 실습 자료110파일/코드230단위와 직접 일치한 후보 파일·정규화 Python파일/셀·충분한 크기의 동일 Python함수는 각각0건이다. 이는 전체 제공 코드가 없거나 20% 이내라는 증명이 아니다. 수정·이름 변경·다른 언어·누락 제공 원본까지 검증하지 않았다.


## 화면 자산 복원 (2026-11-23 갱신)

기존 화면 자산을 복원했으며, 파일별 유입 경로와 외부 자산 구분은 [ASSET_SOURCES.md](ASSET_SOURCES.md)를 참고. 실제 데이터·인증정보는 반출 대상에서 제외.

## 유튜브·레시피 콘텐츠 제외

실제 유튜브 영상·썸네일·레시피 자료와 수집 결과는 반출 대상에서 제외. 소개 페이지의 실제 영상 ID·레시피 제목 4건도 제거했다. 팀이 구현한 화면·API·수집기와 일반 영상 표시 로직은 유지한다. 레시피 목업 목록은 비어 있다.
