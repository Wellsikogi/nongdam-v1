# 이미지·폰트 출처와 복원 내역

검토일: 2026-11-23. SSAFY 내부 반출 검토용 사본에 기존 화면 자산을 복원했다. Git 기록은 유입 증거이며 원제작자나 공개 허락을 대신 증명하지 않는다. 이미지 전체를 SSAFY 제공 자료로 분류하지 않는다.

## 구분

- 프로젝트 화면 자산: 로고·품목 그림·UI 아이콘 등. 팀 원본 저장소의 파일과 SHA가 일치하도록 복원. 추가 커밋·사용 경로를 아래 표에 기록. 원제작자·외부 원전이 기록에 없으면 미확인으로 표시.
- 외부 기관 로고: 기상청·KAMIS 식별 로고. 팀 창작물로 표시하지 않고 최초 입수 경로·이용조건 확인 대상으로 구분.
- 외부 폰트: 코드에 기재된 제공처와 라이선스 출처를 별도로 기록.

## 폰트 출처

Gmarket Sans: https://corp.gmarket.com/fonts/ . 공식 TTF 배포본을 사용하고 폰트 내부 LICENSE 전문을 frontend/public/fonts/OFL.txt에 보존. 기존 변환 WOFF2는 반출본에 넣지 않았다.

## 파일별 근거

| 파일 | 구분 | 확인한 유입 기록 | 남은 확인 |
|---|---|---|---|
| `frontend/public/favicon.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/icons/bell.png` | 프로젝트 화면 자산 | 0aa96b2 / 2026-09-01 / CHO KYU HONG / feat/fe/가격 정보 페이지 구조 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/icons/heart.png` | 프로젝트 화면 자산 | d5fa599 / 2026-09-08 / CHO KYU HONG / fix/fe/아이콘 수정, 메인 하단 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/icons/profile.png` | 프로젝트 화면 자산 | d5fa599 / 2026-09-08 / CHO KYU HONG / fix/fe/아이콘 수정, 메인 하단 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/logo-mark-light.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/logo-mark.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/apple.png` | 프로젝트 화면 자산 | 9f90b8e / 2026-08-26 / CHO KYU HONG / feat/fe/아이콘, 폰트 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/asparagus.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/bacon.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/banana.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/barley.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/beans.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/beef.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/blueberry.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/bokchoy.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/bread.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/broccoli.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/cabbage.png` | 프로젝트 화면 자산 | 9f90b8e / 2026-08-26 / CHO KYU HONG / feat/fe/아이콘, 폰트 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/carrot.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/cauliflower.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/cheese.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/cherry.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/cherrytomato.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/chilipepper.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/chive.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/corn.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/cucumber.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/egg.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/eggcarton.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/eggplant.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/enokimushroom.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/fish.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/garlic.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/ginger.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/grape.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/greencabbage.png` | 프로젝트 화면 자산 | f1fa18b / 2026-08-27 / CHO KYU HONG / feat/fe/서비스 소개 페이지 추가, 좋아요 비로그인 제한 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/greenonion.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/honey.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/kingoystermushroom.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/kiwi.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/lemon.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/lettuce.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/lotusroot.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/melon.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/milk.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/mungbean.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/onion.png` | 프로젝트 화면 자산 | 9f90b8e / 2026-08-26 / CHO KYU HONG / feat/fe/아이콘, 폰트 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/orange.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/oystermushroom.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/peach.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/peanut.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/pear.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/perilla.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/persimmon.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/potato.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/pumpkin.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/radish.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/redbean.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/redpepper.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/rice.png` | 프로젝트 화면 자산 | 9f90b8e / 2026-08-26 / CHO KYU HONG / feat/fe/아이콘, 폰트 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/ricestalk.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/sesame.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/shiitake.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/shrimp.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/spinach.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/sprout.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/strawberry.png` | 프로젝트 화면 자산 | 9f90b8e / 2026-08-26 / CHO KYU HONG / feat/fe/아이콘, 폰트 수정 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/sweetpotato.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/tofu.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/tomato.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/turnip.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/waterdropwort.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/watermelon.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/yellowpepper.png` | 프로젝트 화면 자산 | 656493e / 2026-08-26 / CHO KYU HONG / feat/fe/홈화면 구조 수정, 배경 점선 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/produce-icons/zucchini.png` | 프로젝트 화면 자산 | d5635e2 / 2026-09-07 / CHO KYU HONG / fix/fe/페이지 구성 수정(회의 기반) | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/source-logos/kamis.png` | 외부 기관 로고 | c411286 / 2026-09-09 / LeeJongmin / feat: 소개 히어로 떠오름 애니메이션, 데이터 출처 로고 링크, 자유게시판 카드 교체·대체 농산물 기능 제거 | 기관명 식별 가능; 최초 다운로드 경로·개별 이용조건 미확인 |
| `frontend/public/source-logos/kma.png` | 외부 기관 로고 | c411286 / 2026-09-09 / LeeJongmin / feat: 소개 히어로 떠오름 애니메이션, 데이터 출처 로고 링크, 자유게시판 카드 교체·대체 농산물 기능 제거 | 기관명 식별 가능; 최초 다운로드 경로·개별 이용조건 미확인 |
| `frontend/public/system-icons/Notification_mark.png` | 프로젝트 화면 자산 | b680308 / 2026-08-27 / LeeJongmin / feat/fe/커뮤니티 네비게이션 개편, 프로필·알림 버튼 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_01_thin_dark.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_01_thin_light.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_02_regular_dark.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_02_regular_light.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_03_bold_dark.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_03_bold_light.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_appicon_dark.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/png/nongdam_appicon_light.png` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_01_thin_dark.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_01_thin_light.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_02_regular_dark.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_02_regular_light.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_03_bold_dark.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_03_bold_light.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_appicon_dark.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/src/assets/logo/svg/nongdam_appicon_light.svg` | 프로젝트 화면 자산 | 99ee44d / 2026-08-24 / LeeJongmin / chore: 로고 및 디자인 에셋 파일 추가 | 팀 저장소 유입·사용 경로 확인; 커밋 기록만으로 원제작자·외부 원전을 확정하지 않음 |
| `frontend/public/fonts/GmarketSansTTFBold.ttf` | 외부 폰트(공식 배포본) | https://corp.gmarket.com/fonts/GmarketSansTTF.zip | 공식 TTF 원본; 폰트 내부 LICENSE 전문을 OFL.txt로 동봉 |
| `frontend/public/fonts/GmarketSansTTFLight.ttf` | 외부 폰트(공식 배포본) | https://corp.gmarket.com/fonts/GmarketSansTTF.zip | 공식 TTF 원본; 폰트 내부 LICENSE 전문을 OFL.txt로 동봉 |
| `frontend/public/fonts/GmarketSansTTFMedium.ttf` | 외부 폰트(공식 배포본) | https://corp.gmarket.com/fonts/GmarketSansTTF.zip | 공식 TTF 원본; 폰트 내부 LICENSE 전문을 OFL.txt로 동봉 |

## 프론트 제작 자산에 대한 사용자 설명

프론트 담당자가 만든 이모티콘·페이지용 이미지는 AI로 제작한 것으로 사용자 설명(2026-11-23). 개별 파일의 제작 기록까지 대조한 결과는 아니며, 외부 기관 로고·폰트에는 적용하지 않는다.
