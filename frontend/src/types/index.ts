/**
 * 가격 신호 — 상승 / 하락 두 가지만 쓴다.
 * (안정·주의 등급은 걷어냈다. 품목은 전일 대비 부호로만 갈린다 — AI 예측 방향이 아니다.
 *  예측 방향은 PriceItem.forecast 문구가 따로 말한다. api/prices.ts toSignal)
 */
export type PriceSignal = 'up' | 'down';

/**
 * 예측 정확도 등급 — 품목별 `100 - 검증 WAPE` 를 90·95% 경계로 나눈 것(lib/accuracyTier).
 * 모델이 아직 정확도를 내지 않은 품목은 '산정 중' 이다. 신뢰확률이 아니다.
 */
export type Confidence = '높음' | '중간' | '낮음' | '산정 중';

/**
 * 품목별 예측 정확도와 그 근거 — catboost_price_forecaster/output.md 의 accuracy 규격.
 * 화면에서는 "예측 정확도 95.8% · 평균 오차율 4.2% 기준 · 학습 데이터 2026.08.31까지" 로 쓴다.
 */
export interface ForecastAccuracyInfo {
  /** 예측 정확도(%) = max(0, 100 - wapePercent) */
  percent: number;
  /** 학습 시 품목별 검증 WAPE(%) — 평균 오차율 */
  wapePercent: number | null;
  /** 모델이 학습한 데이터의 마지막 날 (yyyy-MM-dd) */
  trainingDataEndDate: string | null;
  modelVersion: string | null;
}

/** 농산물 대분류 — 가격정보 페이지의 카테고리 드롭다운(전체/과일/채소/곡물) 필터용 */
export type ProduceCategory = 'fruit' | 'vegetable' | 'grain';

/**
 * 가격 시계열의 한 점. 실제 관측값과 예측값을 한 배열에 섞어 담되 `forecast`
 * 플래그로 구분해서, 그래프가 실선/점선을 나누고 툴팁이 "실제가 / 예상가"를
 * 그대로 말해줄 수 있게 한다.
 */
export interface PricePoint {
  /** ISO 날짜 (yyyy-MM-dd) */
  date: string;
  price: number;
  /** true 면 예측값(점선), false 면 실제 관측값(실선) */
  forecast: boolean;
}

/** 농산물 가격 정보 — 가격은 전부 1kg 기준 원화(원/kg) */
export interface PriceItem {
  itemId: string;
  name: string;
  /** 가격 기준 + 등급 (예: "1kg · 상품"). 포기·개 환산은 lib/priceUnit 이 따로 붙인다 */
  unit: string;
  /** 현재가(원/kg) */
  price: number;
  /** 전일 대비 변동률(%) — 가장 최근 가격과 그 직전 가격의 차이 */
  changePct: number;
  signal: PriceSignal;
  category: ProduceCategory;
  /** 조회수 — 정렬 기준 중 하나. 실제 집계 연동 전까지는 0 또는 목업값. */
  views: number;
  /** 단기 예상 (예: "7일 후 4,600원 예상") */
  forecast: string;
  /** 가격 변동 원인 */
  reason: string;
  confidence: Confidence;
  /** 예측 정확도. 예측이 없거나 재학습 전 모델이면 null — 화면은 "산정 중" */
  accuracy: ForecastAccuracyInfo | null;
  /** 최근 7일 가격 추이 (미니 차트용, 오래된 순) */
  history: number[];
  /** history 와 같은 길이·순서의 날짜(ISO). 그래프 X축·툴팁에 쓴다. */
  historyDates: string[];
  /** 7일 후 예상 가격 (숫자값 — forecast 문구와 별개로 그래프에 쓴다) */
  forecastPrice: number;
  /**
   * 향후 예측 시계열 (다음날부터 오래된 순). 마지막 값이 forecastPrice 와 같다.
   * "미래의 장보기"에서 최저가 시점을 찾고, 그래프의 점선 구간을 그리는 데 쓴다.
   */
  forecastPoints: PricePoint[];
}

/**
 * 레시피 재료 — 원문의 재료가 조미료까지 전부 들어온다.
 * 가격을 추적하는 36종(lib/produceCatalog)만 itemId 가 있고, 그 재료만 아이콘·가격 링크·
 * 재료비 계산에 들어간다. itemId 가 없는 재료(간장·설탕·식용유 등)는 이름과 분량만 보인다.
 */
export interface RecipeIngredient {
  /** 서비스 품목 코드 (= products.product_code). 가격 추적 품목에만 있다 */
  itemId?: string;
  /** 화면에 보여줄 재료명 — 품목명에 손질 상태를 덧붙일 수 있다 ("깐마늘") */
  label: string;
  /** 원문의 소제목([양념장] [계란찜] …). 재료가 묶여 있는 레시피에서만 있다 */
  section?: string;
  /** 정량 표기 (예: "1/2통 (500g)"). 원문에 없으면 빈 문자열 — 단, 추정(estimated)이면 기본 분량 표기("약간(3g)") */
  amount: string;
  /**
   * kg 환산 수량 — 재료비 계산에 쓴다.
   * 원문에 분량이 없는 36종 재료(참깨·대파 같은 고명)는 서버가 기본 분량표로 채워 주고
   * estimated 를 켠다. 기본값도 없으면 null 이고 lib/recipeCost 가 계산에서 뺀다.
   */
  quantityKg: number | null;
  /** 원문에 분량이 없어 기본 분량으로 추정했는가 — 화면은 "추정"으로 표시한다 */
  estimated?: boolean;
  /** 분량 단위 — 액체(단가표 기준 L)는 'ml', 그 밖은 'g'. 숟가락·컵 표기를 바꿔 보일 때 쓴다 */
  unit?: 'g' | 'ml';
  /** 공산품 단가표 항목 이름 — 고정가로 계산되는 재료(조미료 등)에만 있다 */
  stapleName?: string;
  /**
   * 고정가 재료비(원). 관리자가 단가를 넣었고 분량을 환산할 수 있을 때만 있다.
   * 시세 품목(itemId 있음)은 항상 없다 — 그쪽은 lib/recipeCost 가 시계열로 계산한다.
   */
  fixedCost?: number;
}

/** 공산품 단가표 한 줄 — 관리자 화면(/admin/staples)이 다룬다 */
export interface StapleItem {
  id: string;
  name: string;
  /** 쉼표 구분 별칭 */
  aliases: string;
  priceBasis: 'KG' | 'L';
  /** 1kg(1L) 당 원. null 이면 미입력 */
  pricePerBasis: number | null;
  /** '1개'로 적힌 재료의 개당 g */
  gramsPerPiece: number | null;
  /** 이 항목에 붙은 레시피 재료 줄 수 */
  usageCount: number;
}

export type StapleItemInput = Omit<StapleItem, 'id' | 'usageCount'>;

/** 레시피 — 숏폼 영상 + 재료 정량. 재료비는 lib/recipeCost 가 가격 데이터로 계산한다 */
export interface Recipe {
  id: string;
  title: string;
  /** 한 줄 소개 — 카드에서 두 줄 고정 높이로 보여준다 */
  summary: string;
  /** '#' 이 붙은 형태 ("#자취요리"). api 계층이 붙여서 내려준다 */
  tags: string[];
  /**
   * 좋아요 수 — 인기 레시피 정렬 기준.
   * 화면에는 여기에 "내가 누른 좋아요"를 더한 값을 보여준다(RecipeLikesContext).
   */
  likes: number;
  /**
   * 로그인한 회원이 이 레시피에 좋아요를 눌러둔 상태인지 — 서버가 내려주는 값이다.
   * (목업에는 없어서 optional 이고, 좋아요가 서버 저장으로 옮겨가면 RecipeLikesContext 가 쓴다.)
   */
  liked?: boolean;
  /**
   * 유튜브 영상 ID(11자). URL 이 아니다 — 썸네일·임베드 주소에 그대로 끼워 넣는다.
   * 영상을 못 찾은 레시피는 없고, 화면은 그 자리에 자리표시를 그린다.
   */
  youtubeId?: string;
  /** 원 글(블로그)이 올라온 날, ISO(yyyy-MM-dd). 목업에는 없다 */
  sourceDate?: string;
  /** 원 글 주소 — 검수 화면에서 대조용으로 연다 */
  sourceUrl?: string;
  /** 노출 여부. 공개 API 로 받은 레시피는 전부 true 고, 관리자 화면에서만 false 가 섞인다 */
  active?: boolean;
  /** 검수 메모 — 사람이 봐야 할 이유. 관리자가 확인하면 지운다(= 검수 완료) */
  reviewNote?: string;
  ingredients: RecipeIngredient[];
}

/** 관리자 검수 목록 필터 — 서버 ?filter= 값과 문자열이 같다 */
export type RecipeReviewFilter = 'needs-review' | 'no-video' | 'inactive' | 'all';

/** 관리자 검수 부분 수정 — 보내지 않은 필드는 그대로, 빈 문자열은 지운다 */
export interface RecipeAdminPatch {
  isActive?: boolean;
  /** 11자 ID 또는 유튜브 URL. '' 이면 영상 없음 */
  youtubeVideoId?: string;
  title?: string;
  summary?: string;
  /** '' 이면 검수 완료 */
  reviewNote?: string;
}

/** 레시피 목록 응답 봉투 — 마이페이지 '좋아하는 레시피'처럼 페이지 단위로 받을 때 (page 는 1부터) */
export interface RecipePage {
  items: Recipe[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

/**
 * 로그인 수단. 소셜 계정(kakao/google)은 이메일·비밀번호를 우리 서비스에서
 * 바꿀 수 없어 마이페이지 '내 정보'에서 해당 항목을 잠근다.
 */
export type AuthProvider = 'local' | 'kakao' | 'google';

/** 로그인한 사용자 */
export interface User {
  id: string;
  /**
   * 회원의 숫자 PK. 게시글·댓글의 `authorId` 와 맞대 "내 글인지"를 판별하는 유일한 키다
   * (`id` 는 이메일이라 맞댈 수 없다). 이 필드가 생기기 전에 로그인해둔 localStorage
   * 사용자에게는 없을 수 있어 optional 이며, 없으면 닉네임 비교로 떨어진다.
   */
  memberId?: number;
  nickname: string;
  /**
   * 프로필 이미지 URL. 아직 백엔드가 내려주지 않으므로 optional 이며,
   * 없으면 헤더 프로필 버튼이 닉네임 첫 글자를 대신 보여준다.
   */
  avatarUrl?: string;
  /**
   * 가입 이메일 — 마이페이지 '내 정보'에서 보여준다.
   * 아직 로그인 응답에 없어 optional 이며, 없으면 목업 값으로 대체한다.
   */
  email?: string;
  /** 계정의 로그인 수단(DB 값) — 없으면 자체 가입(local)으로 본다 */
  provider?: AuthProvider;
  /**
   * **이번 세션**에서 실제로 누른 로그인 버튼. 소셜 콜백에서만 채워진다.
   * `provider` 와 다를 수 있다 — 이메일이 같은 기존 자체 가입 계정으로 카카오 로그인이
   * 들어가면 provider 는 local, loginMethod 는 kakao 다. 마이페이지가 이 차이를 설명한다.
   */
  loginMethod?: AuthProvider;
  /**
   * 권한. 서버(`MemberResponse.role`)가 내려준다.
   *
   * 관리자 화면(신고 관리 · 레시피 검수 등)의 진입 링크를 보여줄지 정하는 데 쓴다.
   * 없으면 일반 사용자로 본다 — 이 필드가 생기기 전에 로그인해 localStorage 에 남은
   * 사용자도 안전하게 USER 로 떨어진다.
   *
   * 실제 권한 검사는 서버(`/api/v1/admin/**` → ROLE_ADMIN)가 하므로 이 값이 틀려도 안전하다.
   */
  role?: MemberRole;
}

/** 회원 권한 — 서버 `MemberRole` enum 과 문자열이 같아야 한다 */
export type MemberRole = 'USER' | 'ADMIN';

/**
 * 알림 종류 — 기획서상 사용자가 기본으로 받는 4가지 갈래
 *  1) 관심 농산물 가격 변동            : price-up / price-down
 *  2) 자유게시판 내 글의 좋아요 · 댓글  : board-like / board-comment
 *  3) 건의게시판 내 글의 댓글          : suggestion-comment
 *  4) 관리자에게 새 건의사항 등록       : suggestion-new
 *  5) 관심 태그 연관 레시피 숏폼 업로드 : recipe-short
 */
export type NotificationKind =
  | 'price-up'
  | 'price-down'
  | 'board-like'
  | 'board-comment'
  | 'suggestion-comment'
  | 'suggestion-new'
  | 'recipe-short';

/**
 * 알림 종류별 수신 여부 — 마이페이지 '알림 설정' 탭에서 켜고 끄며,
 * 꺼진 종류는 헤더 알림 드롭다운에서 아예 보이지 않는다.
 */
export type NotificationSettings = Record<NotificationKind, boolean>;

/** 헤더 알림 드롭다운에 쌓이는 알림 한 건 */
export interface AppNotification {
  id: string;
  kind: NotificationKind;
  /** 알림을 유발한 대상 (품목명 · 글 제목 등) */
  target: string;
  /** 알림 본문 */
  message: string;
  /**
   * 서버가 내려준 ISO 시각. '10분 전' 같은 상대 표기는 그리는 시점에
   * lib/notification.ts 의 formatNotificationTime 이 계산한다 —
   * 문자열로 받아두면 알림함을 열어둔 채 시간이 흘렀을 때 값이 굳는다.
   */
  createdAt: string;
  read: boolean;
  /** 클릭 시 이동할 경로 */
  to: string;
}

/**
 * 건의게시판 카테고리 — MVP 글쓰기 스펙(제목 · 카테고리 · 내용)의 일부.
 * 백엔드 연동 시 동일한 값의 enum 과 맞춰야 한다 (docs/community/SUGGESTION_BOARD_BE_SPEC.md 참고).
 */
export type SuggestionCategory = 'price' | 'recipe' | 'bug' | 'etc';

/**
 * 건의 처리 상태 — 작성 시점에는 입력되지 않고, 운영진이 이후 갱신하는 값이다.
 * MVP 에서는 목업 고정값으로만 표시한다. 진행 순서는 아래 나열 순서와 같다
 * (접수 전 → 접수 완료 → 검토 중 → 반영 중 → 반영 완료 / 반려).
 */
export type SuggestionStatus =
  | '접수 전'
  | '접수 완료'
  | '검토 중'
  | '반영 중'
  | '반영 완료'
  | '반려';

/** 건의게시판 게시글 (MVP: 목업 데이터 기준) */
export interface SuggestionPost {
  id: string;
  title: string;
  content: string;
  category: SuggestionCategory;
  authorNickname: string;
  status: SuggestionStatus;
  /** ISO 시각 */
  createdAt: string;
  /**
   * 관리자가 댓글을 남긴 적이 있는지 — 목록 페이지의 "관리자 확인" 표시에 쓰인다.
   * 게시글 자체에 저장되는 값이 아니라 목록 조회 시 댓글 데이터로 파생시킨 값이라 optional.
   */
  hasAdminReply?: boolean;
}

/**
 * 건의 댓글 작성자 유형 — 작성자 본인 또는 관리자만 남길 수 있어야 한다.
 * (BE 연동 전까지는 프론트에서 접근 제어 없이 선택값으로만 구분한다)
 */
export type SuggestionCommentAuthorType = 'author' | 'admin';

/** 건의게시글 댓글 (MVP: 목업 데이터 기준) */
export interface SuggestionComment {
  id: string;
  postId: string;
  authorId?: string;
  authorType: SuggestionCommentAuthorType;
  authorNickname: string;
  content: string;
  /** ISO 시각 */
  createdAt: string;
}

/** 자유게시판 게시글 */
export interface FreeBoardPost {
  id: string;
  title: string;
  content: string;
  authorNickname: string;
  authorId?: string;
  likeCount: number;
  /** 조회수 — 상세를 열 때마다 서버가 1 올린다(V26). 구버전 응답에는 없어 0 으로 채운다 */
  viewCount: number;
  /** 댓글 수 — 목록에서 제목 옆에 [3] 으로 붙인다 */
  commentCount: number;
  /**
   * 공지인지 — 관리자(ADMIN)가 쓴 글. 서버가 작성자 역할로 판별해 내려주며, 공지는 최신·인기
   * 목록에서 빠지고 게시판 맨 위 공지 섹션(sort=notice)에만 나온다.
   */
  notice: boolean;
  /**
   * 작성일 — 최초 작성 시각으로 시작하고, 작성자·관리자가 글을 수정하면
   * 그 수정 시각으로 값이 갱신된다. 목록 정렬도 이 값(최신순) 기준이다.
   */
  createdAt: string;
  /** 마지막 수정 시각. 목록 정렬과 화면 표시 기준으로 사용한다. */
  updatedAt?: string;
  /**
   * 로그인한 회원이 이 글에 좋아요를 눌러둔 상태인지 — 서버가 내려주는 값이다.
   * (목업 데이터에는 없어서 optional 이고, api 계층에서 false 로 채워 내려온다.)
   */
  liked?: boolean;
  /** 첨부 이미지 URL */
  imageUrls?: string[];
  /**
   * 신고로 블라인드 처리된 글인지.
   *
   * 목록/상세에서 일반 사용자에게는 애초에 내려오지 않으므로, 이 값이 true 로 보이는 건
   * **작성자 본인의 마이페이지**와 **관리자 시점 목록** 뿐이다.
   * 값이 없으면(구버전 응답) 가려지지 않은 것으로 본다.
   */
  blinded?: boolean;
}

/** 자유게시판 검색 카테고리 — 서버의 field 파라미터 값과 문자열이 같아야 한다 */
export type FreeBoardSearchField = 'title' | 'author' | 'content' | 'title_content';

/** 목록 응답 봉투 — 검색·페이징 결과를 총 개수와 함께 받는다 (page 는 1부터) */
export interface FreeBoardPostPage {
  items: FreeBoardPost[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

/** 자유게시판 댓글 */
export interface FreeBoardComment {
  id: string;
  postId: string;
  authorNickname: string;
  authorId?: string;
  /** 서버가 계산한 원 게시글 작성자 여부 */
  postAuthor?: boolean;
  content: string;
  /** ISO 시각 */
  createdAt: string;
  updatedAt?: string;
  /**
   * 신고로 블라인드 처리된 댓글인지 — true 면 본문 대신 안내 문구를 그 자리에 놓는다.
   * 서버는 블라인드 댓글도 목록에 남기되 본문을 빈 문자열로 비워 보낸다(관리자만 원문).
   */
  blinded?: boolean;
}

/** 마이페이지 '작성한 댓글'에서 쓰는, 어느 글에 단 댓글인지까지 담은 형태 */
export interface MyComment {
  id: string;
  /** 댓글을 단 게시판 */
  board: 'free' | 'suggestion';
  postId: string;
  /** 댓글 박스 상단에 작게 보여줄 원 게시글 제목 */
  postTitle: string;
  content: string;
  /** ISO 시각 */
  createdAt: string;
}

/* ── 신고 ─────────────────────────────────────────────────────
   아래 세 문자열 유니온은 서버 enum(ReportTargetType / ReportReason /
   ReportStatus)과 값이 정확히 같아야 한다. 표시 문구는 lib/report.ts 에 둔다.
   ─────────────────────────────────────────────────────────── */

/** 신고 대상 — 게시글 / 댓글 */
export type ReportTargetType = 'POST' | 'COMMENT';

/** 신고 사유 */
export type ReportReason = 'SPAM' | 'ABUSE' | 'FALSE_PRICE' | 'ETC';

/** 신고 처리 상태 */
export type ReportStatus = 'PENDING' | 'RESOLVED_BLIND' | 'DISMISSED';

/** 신고 접수 결과 — 임계값에 걸리면 그 자리에서 대상이 블라인드된다 */
export interface ReportCreateResult {
  reportId: number;
  status: string;
  /** 이번 신고로 대상이 블라인드됐는지 */
  targetBlinded: boolean;
  message: string;
}

/** 사유 한 종류의 건수 — "스팸 2 · 욕설 1" 처럼 보여준다 */
export interface ReportReasonCount {
  reason: ReportReason;
  count: number;
}

/**
 * 관리자 신고 목록의 한 행 = **신고 대상 하나**.
 *
 * 예전에는 신고 1건이 1행이라 같은 글에 3건이 들어오면 목록에 3줄이 떴다. 이제 대상 단위로
 * 묶여 오고, 사유 분포·신고자·대상 정보(제목·본문·작성자)가 한 행에 함께 실린다.
 */
export interface AdminReport {
  /**
   * 조치 API 에 넘길 **대표** 신고 id (그 대상의 가장 오래된 신고).
   * 조치는 대상 단위로 일괄 적용되므로 그룹 안 어느 id 를 넘겨도 결과가 같다.
   */
  reportId: number;
  targetType: ReportTargetType;
  targetId: number;

  /** 이 대상에 접수된 신고 총 건수 */
  reportCount: number;
  /** 그중 아직 처리되지 않은 건수 — 블라인드 임계값이 세는 값이다 */
  pendingCount: number;
  reasons: ReportReasonCount[];
  reporterNicknames: string[];
  /** 신고자들이 남긴 상세 사유 (빈 것은 서버가 걸러낸다) */
  details: string[];

  /** 그룹 상태 — 미처리가 하나라도 있으면 PENDING */
  status: ReportStatus;
  targetBlinded: boolean;
  firstReportedAt: string;
  lastReportedAt: string;

  /** 게시글 신고면 대상 글 id, 댓글 신고면 소속 게시글 id — 화면 라우팅에 쓴다 */
  targetPostId?: number | null;
  /** 게시글 신고면 그 글 제목, 댓글 신고면 소속 게시글 제목 */
  targetTitle?: string | null;
  /** 신고된 본문 — 게시글이면 글 본문, 댓글이면 댓글 본문 (서버가 300자로 자른다) */
  targetContentPreview?: string | null;
  /** 신고된 콘텐츠를 쓴 사람 — 댓글 신고면 댓글 작성자다 */
  targetAuthorNickname?: string | null;
  /**
   * 대상이 이미 삭제됐는지. 신고 행에는 대상 FK 가 없어 관리자가 글을 지워도 행은 남는다.
   * true 면 위 네 필드는 비어 있다.
   */
  targetDeleted: boolean;
}

export interface AdminReportPage {
  items: AdminReport[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
}

/** 제재 요청 — suspensionDays 만 필수 */
export interface SanctionInput {
  suspensionDays: number;
  contentDeletionDays?: number;
  deletePosts?: boolean;
  deleteComments?: boolean;
  reason?: string;
}

/** 신고 건 기준 제재 결과 */
export interface SanctionResult {
  reportId: number;
  memberId: number;
  targetType: ReportTargetType;
  targetId: number;
  targetDeleted: boolean;
  suspendedUntil: string;
  reportStatus: ReportStatus;
  deletedPostCount: number;
  deletedCommentCount: number;
}
