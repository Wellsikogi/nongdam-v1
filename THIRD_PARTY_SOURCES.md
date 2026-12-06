# 참조 코드·라이브러리 출처 기록

이 목록은 후보 코드가 선언한 의존성과 로컬 설치 메타데이터를 근거로 한다. 실제 웹 이용조건·권리자 동의·전이 의존성 전체 의무를 검증한 결과가 아니다. 미확인 라이선스를 추정하지 않았고 팀 코드 전체에 새 라이선스를 부여하지 않는다.

## 프론트 직접 의존성

| 이름 | 잠금 버전 | 라이선스 선언 | 소스/홈페이지 선언 |
|---|---|---|---|
| @phosphor-icons/react | 2.1.10 | MIT | phosphor-icons/react |
| @tailwindcss/vite | 4.3.3 | MIT | https://github.com/tailwindlabs/tailwindcss.git |
| @types/react | 18.3.31 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped.git |
| @types/react-dom | 18.3.7 | MIT | https://github.com/DefinitelyTyped/DefinitelyTyped.git |
| @vitejs/plugin-react | 4.7.0 | MIT | https://github.com/vitejs/vite-plugin-react.git |
| lenis | 1.3.26 | MIT | https://github.com/darkroomengineering/lenis.git |
| react | 18.3.1 | MIT | https://github.com/facebook/react.git |
| react-dom | 18.3.1 | MIT | https://github.com/facebook/react.git |
| react-router-dom | 6.30.6 | MIT | https://github.com/remix-run/react-router |
| tailwindcss | 4.3.3 | MIT | https://github.com/tailwindlabs/tailwindcss.git |
| typescript | 5.9.3 | Apache-2.0 | https://github.com/microsoft/TypeScript.git |
| vite | 5.4.21 | MIT | https://github.com/vitejs/vite.git |

전이 의존성 전체의 잠금 라이선스 선언은 THIRD_PARTY_SOURCES.json의 npm_transitive에 있다. 설치된 라이브러리 본문은 소스 ZIP에 넣지 않는다.

## Python·Java

Python 17개 패키지의 선언 위치/버전 조건과, 설치되어 있는 경우 METADATA의 출처·라이선스를 JSON에 기록했다. 설치하지 않은 패키지와 웹 이용조건은 미확인이다.
Java 20개 의존성 선언의 Maven 좌표·scope·관리 버전 여부를 JSON에 기록했다. 실제 해결 버전과 라이선스는 Java 환경 부재로 미검증이다.

Gradle wrapper 스크립트 고지와 JAR 내부 Apache 2.0 라이선스 원문은 backend/gradle/wrapper/LICENSE에 보존했다. wrapper는 팀 자체 작성 분량으로 세지 않는다.

## 제공 실습 자료 및 업무 참조

확인한 실습자료 폴더명: ai-special-skeleton, 15th-ai2. README에 실습·조교 코드 참고 안내가 있다. 이들 원본 폴더·노트북·학습 데이터·이미지·모델·testsuitedatabases는 후보에 복사하지 않았다. 선별110파일과 Python/노트북230단위 대조에서 직접 일치는0건이지만 전체 스켈레톤 비중은 미확정이다.

CSV 참조/양식 16개의 출처는 전부 확정하지 못했다. 참조로 남겼다는 이유로 재배포 권한을 갖췄다고 주장하지 않는다. 1단계와 2단계의 공유 코드는 연속 개발로 설명하며 두 번 독립 개발한 것으로 표현하지 않는다.


## 화면 자산 복원 (2026-11-23 갱신)

기존 화면 자산을 복원했으며, 파일별 유입 경로와 외부 자산 구분은 [ASSET_SOURCES.md](ASSET_SOURCES.md)를 참고. 실제 데이터·인증정보는 반출 대상에서 제외.
