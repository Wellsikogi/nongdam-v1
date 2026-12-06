# 농담 (NONGDAM) 1단계

공공 데이터로 농산물 소매가격을 예측하는 서비스입니다. 6명이 함께 만든 프로젝트의 1단계(2026.08부터 2026.09까지) 소스입니다. 2단계에서는 도매가격 예측으로 바꿨습니다. 이후 이어서 개발한 2단계 소스는 [nongdam](https://github.com/Wellsikogi/nongdam)에 있습니다. 두 단계는 같은 코드에서 이어서 개발했기 때문에 겹치는 코드가 있습니다.

## 내 역할: 데이터 파이프라인

- 공공 API 수집기와 Airflow 일일 배치 구현
- Spark 정제 작업 구현, AI와 백엔드에 넘길 데이터 형식 정의

주로 작업한 위치는 `data-infra/`입니다. `backend/`, `frontend/`, `catboost_price_forecaster/`는 팀원과 함께 만든 부분입니다.

## 구성

| 폴더 | 내용 |
| --- | --- |
| `data-infra/` | 수집기, Spark 잡, Airflow DAG, 검증과 게시 도구, 테스트 |
| `catboost_price_forecaster/` | 가격 예측 학습, 예측, 특성 구성 코드와 테스트 |
| `backend/` | Java, Spring Boot API와 스키마 정의 |
| `frontend/` | React, TypeScript 화면과 API 클라이언트 |
| `ai-server/` | Dockerfile과 requirements만 있음 |

## 포함하지 않은 것

- 실제 `.env`, API 키, 운영 주소, 운영 Compose와 CI 설정
- 수집 원본, 학습 데이터, 모델 가중치, DB 덤프, 회원과 게시글 데이터
- 실제 유튜브 영상, 레시피 자료
- 원래 저장소의 Git 이력

`.env.example`에는 변수 이름만 있습니다. 데이터와 seed를 뺐기 때문에 운영 화면 전체가 그대로 재현되지는 않습니다.

## 실행해 본 것

```sh
cd frontend
npm ci
npm run build
```

```sh
cd data-infra
python -m pip install -r requirements/dev.txt -r requirements/collector.txt tzdata
python -m pytest -c pytest.ini -q tests/unit/test_raw_bundle.py tests/unit/test_auction_api_keys.py tests/unit/test_price_calendar.py --basetemp=.pytest-tmp
```

2026-11-20 기준으로 프론트 타입 검사와 빌드, 위 단위 테스트 11개가 통과했습니다. Spark, Airflow 런타임, 백엔드 테스트, 실제 수집과 전체 기동은 이 사본에서 실행하지 않았습니다.

## 출처와 이용 조건

교육 과정 운영 측의 반출 승인을 받은 범위만 올렸습니다. 이미지, 로고, 폰트 출처는 [ASSET_SOURCES.md](ASSET_SOURCES.md), 외부 코드와 자료 출처는 [THIRD_PARTY_SOURCES.md](THIRD_PARTY_SOURCES.md), 의존성 목록은 `DEPENDENCIES.json`에 있습니다. Gmarket Sans 폰트는 폰트 안의 라이선스를 따릅니다. 팀 공동 결과물이라 별도 오픈소스 라이선스는 붙이지 않았습니다.
