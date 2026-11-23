package com.nongdam.backend.domain.recipe.entity;

import jakarta.persistence.*;
import lombok.*;

import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 레시피 — V12__add_recipes.sql 의 recipes 테이블.
 *
 * 컬럼 이름은 Spring 의 물리 명명 전략이 camelCase 를 snake_case 로 바꿔 맞춘다.
 * ddl-auto 가 validate 라서 타입이 마이그레이션과 다르면 기동 시점에 죽는다 —
 * INTEGER 는 int/Integer, DATE 는 LocalDate, TIMESTAMP 는 LocalDateTime 으로 맞춘다.
 *
 * 재료·태그 컬렉션은 여기 두지 않고 RecipeService 가 recipe_id 묶음으로 따로 읽는다.
 * 페이지 조회에 컬렉션 fetch join 을 걸면 Hibernate 가 메모리에서 페이징하고(전체 로드),
 * 지연 로딩으로 두면 200건 페이지에 쿼리 400개가 나가기 때문이다.
 */
@Entity
@Table(name = "recipes")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class Recipe {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "recipe_id")
    private Long id;

    @Column(nullable = false, length = 200)
    private String title;

    /** 카드용 한 줄 소개. 시드는 분량 기준 메모만 넣었고, 없으면 NULL 이다. */
    @Column(length = 300)
    private String summary;

    /** 유튜브 영상 ID(11자). URL 이 아니다 — 프론트가 썸네일·임베드 주소에 그대로 끼워 넣는다. */
    @Column(length = 20)
    private String youtubeVideoId;

    private Integer videoDurationSec;

    /** 어디서 온 레시피인지. 첫 시드는 'CHEF_CHOICE_BLOG', 회원이 올리면 'MEMBER' 를 쓴다. */
    @Column(nullable = false, length = 50)
    private String sourceName;

    /** 출처 안의 식별자 — 블로그 글 번호. (sourceName, sourceRef) 가 UNIQUE 다. */
    @Column(length = 100)
    private String sourceRef;

    @Column(length = 500)
    private String sourceUrl;

    /** 원 글이 올라온 날. createdAt 은 시드 시각이라 전부 같아서 최신순은 이 값으로 매긴다. */
    private LocalDate sourceDate;

    /** 자유게시판처럼 recipe_likes 와 함께 애플리케이션이 갱신한다 (트리거 없음). */
    @Column(nullable = false)
    @Builder.Default
    private int likeCount = 0;

    @Column(nullable = false)
    @Builder.Default
    private int viewCount = 0;

    /** products.isActive 와 같은 뜻 — 목록에서만 숨기고 지우지는 않는다. */
    @Column(nullable = false)
    @Builder.Default
    private boolean isActive = true;

    /**
     * 검수 메모 (V14). 시드가 "영상 없음", "매칭 신뢰도 중간" 처럼 사람이 봐야 할 이유를
     * 적어 두고, 관리자가 확인하면 지운다(NULL). 검수 화면의 '검수 필요' 필터는
     * 이 값이 있거나 영상이 없는 레시피를 고른다.
     */
    @Column(length = 200)
    private String reviewNote;

    @Column(nullable = false, updatable = false)
    @Builder.Default
    private LocalDateTime createdAt = LocalDateTime.now();

    @Column(nullable = false)
    @Builder.Default
    private LocalDateTime updatedAt = LocalDateTime.now();

    /** 좋아요 수는 recipe_likes 와 함께 애플리케이션이 맞춘다 — 자유게시판(FreeBoardPost)과 같은 방식 */
    public void increaseLikeCount() {
        this.likeCount++;
    }

    public void decreaseLikeCount() {
        if (this.likeCount > 0) {
            this.likeCount--;
        }
    }

    /** 상세를 열 때마다 1 — 좋아요가 아직 없는 초기에는 이 값이 유일한 인기 신호다 */
    public void increaseViewCount() {
        this.viewCount++;
    }

    /* ─── 관리자 검수 화면에서 고치는 것들. null/빈 값의 해석은 서비스가 끝내고 넘긴다. ─── */

    public void rename(String title) {
        this.title = title;
        touch();
    }

    public void changeSummary(String summary) {
        this.summary = summary;
        touch();
    }

    /** 11자 ID 또는 null(영상 없음). URL 을 ID 로 바꾸는 건 서비스 몫이다. */
    public void changeVideo(String youtubeVideoId) {
        this.youtubeVideoId = youtubeVideoId;
        touch();
    }

    public void changeActive(boolean active) {
        this.isActive = active;
        touch();
    }

    /** null 로 지우는 것이 '검수 완료'다 */
    public void changeReviewNote(String reviewNote) {
        this.reviewNote = reviewNote;
        touch();
    }

    private void touch() {
        this.updatedAt = LocalDateTime.now();
    }
}
