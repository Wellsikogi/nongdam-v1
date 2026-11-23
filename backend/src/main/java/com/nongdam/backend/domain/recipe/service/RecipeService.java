package com.nongdam.backend.domain.recipe.service;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.recipe.dto.RecipeAdminUpdateRequest;
import com.nongdam.backend.domain.recipe.dto.RecipePageResponse;
import com.nongdam.backend.domain.recipe.dto.RecipeResponse;
import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.entity.RecipeDefaultAmount;
import com.nongdam.backend.domain.recipe.entity.StapleDefaultAmount;
import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import com.nongdam.backend.domain.recipe.entity.RecipeLike;
import com.nongdam.backend.domain.recipe.entity.RecipeTag;
import com.nongdam.backend.domain.recipe.repository.RecipeDefaultAmountRepository;
import com.nongdam.backend.domain.recipe.repository.StapleDefaultAmountRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeIngredientRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeLikeRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeTagRepository;
import com.nongdam.backend.global.exception.MemberNotFoundException;
import com.nongdam.backend.global.exception.RecipeNotFoundException;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class RecipeService {

    /**
     * 페이지 크기 상한. 프론트(api/recipes.ts)가 200개씩 끊어 totalPages 까지 받아간다 —
     * 추천 정렬(재료비 낙폭)을 프론트가 가격 데이터와 함께 계산하려면 후보 전체가 필요해서다.
     */
    static final int MAX_SIZE = 200;

    /**
     * 기본 정렬. 좋아요가 쌓이기 전에는 실질적으로 원 글이 새로운 순이다.
     * sourceDate 가 NULL 인 레시피(회원 작성 등)는 뒤로 보낸다 — PostgreSQL 은 DESC 에서
     * NULL 을 앞에 두기 때문에 명시하지 않으면 날짜 없는 글이 맨 앞에 뜬다.
     */
    private static final Sort DEFAULT_SORT = Sort.by(
            Sort.Order.desc("likeCount"),
            Sort.Order.desc("sourceDate").nullsLast(),
            Sort.Order.desc("id"));

    private final RecipeRepository recipes;
    private final RecipeIngredientRepository ingredients;
    private final RecipeTagRepository tags;
    private final RecipeLikeRepository likes;
    private final RecipeDefaultAmountRepository defaultAmounts;
    private final StapleDefaultAmountRepository stapleDefaultAmounts;
    private final MemberRepository members;

    /**
     * 노출 중인 레시피 목록. productCode 를 주면 그 품목이 들어간 것만 (품목 상세의 연계 레시피).
     * 비로그인이어도 읽을 수 있고, 로그인했으면 liked 가 채워진다.
     */
    public RecipePageResponse getRecipes(int page, int size, String productCode, Authentication authentication) {
        int safePage = Math.max(1, page);
        int safeSize = Math.min(Math.max(1, size), MAX_SIZE);
        Page<Recipe> result = (productCode == null || productCode.isBlank())
                ? recipes.findAllByIsActiveTrue(PageRequest.of(safePage - 1, safeSize, DEFAULT_SORT))
                : recipes.findActiveByProductCode(productCode.trim(), PageRequest.of(safePage - 1, safeSize));
        return toPageResponse(result, safePage, safeSize, authentication);
    }

    /**
     * 상세는 is_active 를 보지 않는다. 숨김은 "목록에 안 보인다"는 뜻이고,
     * 링크로 직접 들어온 사람에게까지 404 를 줄 이유는 없다.
     * 열 때마다 조회수를 1 올리므로 읽기 전용 트랜잭션이 아니다.
     */
    @Transactional
    public RecipeResponse getRecipe(Long recipeId, Authentication authentication) {
        Recipe recipe = find(recipeId);
        recipe.increaseViewCount();
        return toResponses(List.of(recipe), authentication).get(0);
    }

    /** 좋아요 — 자유게시판과 같은 규약: 이미 눌렀으면 409, 갱신된 레시피를 돌려준다. */
    @Transactional
    public RecipeResponse like(Long recipeId, Authentication authentication) {
        Recipe recipe = find(recipeId);
        Member member = currentMember(authentication);
        if (likes.existsByRecipeIdAndMemberId(recipeId, member.getId())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "이미 좋아요를 눌렀습니다.");
        }
        likes.save(RecipeLike.builder().recipe(recipe).member(member).build());
        recipe.increaseLikeCount();
        return toResponses(List.of(recipe), authentication).get(0);
    }

    @Transactional
    public RecipeResponse unlike(Long recipeId, Authentication authentication) {
        Recipe recipe = find(recipeId);
        Member member = currentMember(authentication);
        if (!likes.existsByRecipeIdAndMemberId(recipeId, member.getId())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "좋아요를 누르지 않은 레시피입니다.");
        }
        likes.deleteByRecipeIdAndMemberId(recipeId, member.getId());
        recipe.decreaseLikeCount();
        return toResponses(List.of(recipe), authentication).get(0);
    }

    /**
     * 내가 좋아요한 레시피 — 마이페이지 탭. 로그인 전용이라 인증이 없으면 401.
     * 숨긴(is_active=false) 레시피도 포함한다 — 내가 누른 것은 내가 봐야 한다.
     */
    public RecipePageResponse getLikedRecipes(int page, int size, Authentication authentication) {
        Member member = currentMember(authentication);
        int safePage = Math.max(1, page);
        int safeSize = Math.min(Math.max(1, size), MAX_SIZE);
        Page<Recipe> result = likes.findLikedRecipesByMemberId(
                member.getId(), PageRequest.of(safePage - 1, safeSize));
        return toPageResponse(result, safePage, safeSize, authentication);
    }

    /* ───────────────────────── 관리자 검수 ───────────────────────── */

    private static final Set<String> ADMIN_FILTERS = Set.of("ALL", "NEEDS_REVIEW", "NO_VIDEO", "INACTIVE");
    private static final Pattern VIDEO_ID = Pattern.compile("^[A-Za-z0-9_-]{11}$");
    /** youtu.be/ID · watch?v=ID · shorts/ID · embed/ID · live/ID — 관리자가 주소창을 그대로 붙여도 받는다 */
    private static final Pattern VIDEO_URL = Pattern.compile(
            "(?:youtu\\.be/|youtube\\.com/(?:watch\\?(?:[^#]*&)?v=|shorts/|embed/|live/))([A-Za-z0-9_-]{11})");

    /**
     * 검수 목록. 권한(ADMIN)은 SecurityConfig 의 /api/v1/admin/** 규칙이 이미 걸러 준다.
     * filter 는 kebab-case(needs-review) 로 받아 상수로 바꾼다. 모르는 값이면 400.
     */
    public RecipePageResponse getRecipesForAdmin(String filter, String q, int page, int size,
                                                 Authentication authentication) {
        String key = (filter == null || filter.isBlank() ? "needs-review" : filter)
                .trim().toUpperCase().replace('-', '_');
        if (!ADMIN_FILTERS.contains(key)) {
            throw new IllegalArgumentException("filter 는 all · needs-review · no-video · inactive 중 하나여야 합니다.");
        }
        String keyword = (q == null || q.isBlank()) ? "" : "%" + q.trim().toLowerCase() + "%";
        int safePage = Math.max(1, page);
        int safeSize = Math.min(Math.max(1, size), MAX_SIZE);
        Page<Recipe> result = recipes.findForAdmin(key, keyword, PageRequest.of(safePage - 1, safeSize));
        return toPageResponse(result, safePage, safeSize, authentication);
    }

    /** 부분 수정. null 은 그대로, 빈 문자열은 지운다 — 규칙은 RecipeAdminUpdateRequest 참고. */
    @Transactional
    public RecipeResponse updateForAdmin(Long recipeId, RecipeAdminUpdateRequest request,
                                         Authentication authentication) {
        Recipe recipe = find(recipeId);
        if (request.getTitle() != null) {
            String title = request.getTitle().trim();
            if (title.isEmpty()) {
                throw new IllegalArgumentException("제목은 비울 수 없습니다.");
            }
            recipe.rename(title);
        }
        if (request.getSummary() != null) {
            String summary = request.getSummary().trim();
            recipe.changeSummary(summary.isEmpty() ? null : summary);
        }
        if (request.getYoutubeVideoId() != null) {
            recipe.changeVideo(normalizeVideoId(request.getYoutubeVideoId()));
        }
        if (request.getIsActive() != null) {
            recipe.changeActive(request.getIsActive());
        }
        if (request.getReviewNote() != null) {
            String note = request.getReviewNote().trim();
            recipe.changeReviewNote(note.isEmpty() ? null : note);
        }
        return toResponses(List.of(recipe), authentication).get(0);
    }

    /** "" → null(영상 없음), 11자 ID 는 그대로, 유튜브 URL 은 ID 만 뽑는다. 그 외는 400. 순수 함수라 테스트가 직접 부른다. */
    public static String normalizeVideoId(String raw) {
        String value = raw.trim();
        if (value.isEmpty()) {
            return null;
        }
        if (VIDEO_ID.matcher(value).matches()) {
            return value;
        }
        Matcher matcher = VIDEO_URL.matcher(value);
        if (matcher.find()) {
            return matcher.group(1);
        }
        throw new IllegalArgumentException("유튜브 영상 ID(11자) 또는 영상 URL 이어야 합니다: " + raw);
    }

    private RecipePageResponse toPageResponse(Page<Recipe> result, int page, int size,
                                              Authentication authentication) {
        return RecipePageResponse.builder()
                .items(toResponses(result.getContent(), authentication))
                .page(page)
                .size(size)
                .totalElements(result.getTotalElements())
                .totalPages(result.getTotalPages())
                .build();
    }

    /**
     * 레시피 묶음의 재료·태그·내 좋아요 여부를 각각 한 번의 IN 쿼리로 읽어 조립한다.
     * 한 페이지(200건)에 쿼리 3~4개 — 레시피, 재료(+품목), 태그, (로그인 시) 좋아요.
     */
    private List<RecipeResponse> toResponses(List<Recipe> list, Authentication authentication) {
        if (list.isEmpty()) {
            return List.of();
        }
        List<Long> ids = list.stream().map(Recipe::getId).toList();
        Map<Long, List<RecipeIngredient>> ingredientsByRecipe = ingredients
                .findAllByRecipeIdInOrderBySortOrderAsc(ids).stream()
                .collect(Collectors.groupingBy(ingredient -> ingredient.getRecipe().getId()));
        Map<Long, List<RecipeTag>> tagsByRecipe = tags
                .findAllByRecipeIdInOrderBySortOrderAsc(ids).stream()
                .collect(Collectors.groupingBy(tag -> tag.getRecipe().getId()));
        Long memberId = currentMemberIdOrNull(authentication);
        Set<Long> likedIds = memberId == null
                ? Set.of()
                : new HashSet<>(likes.findLikedRecipeIds(memberId, ids));
        // 기본 분량표 — 그램이 없는 줄을 채우는 데 쓴다. 둘 다 백 줄 남짓이라 통째로 읽는다.
        // 36종 품목(고명·곁들임 채소)과 단가표 부재료(후추·식용유 같은 조미료)를 따로 든다.
        Map<Long, RecipeDefaultAmount> defaults = defaultAmounts.findAll().stream()
                .collect(Collectors.toMap(RecipeDefaultAmount::getProductId, amount -> amount));
        Map<Long, StapleDefaultAmount> stapleDefaults = stapleDefaultAmounts.findAll().stream()
                .collect(Collectors.toMap(StapleDefaultAmount::getStapleId, amount -> amount));
        return list.stream()
                .map(recipe -> RecipeResponse.from(
                        recipe,
                        ingredientsByRecipe.getOrDefault(recipe.getId(), List.of()),
                        tagsByRecipe.getOrDefault(recipe.getId(), List.of()),
                        likedIds.contains(recipe.getId()),
                        defaults,
                        stapleDefaults))
                .toList();
    }

    private Recipe find(Long recipeId) {
        return recipes.findById(recipeId).orElseThrow(() -> new RecipeNotFoundException(recipeId));
    }

    /** JwtAuthenticationFilter 가 principal 에 회원 id(Long)를 넣어 준다 — 자유게시판과 같은 해석 */
    private Long currentMemberIdOrNull(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            return null;
        }
        return memberId;
    }

    private Member currentMember(Authentication authentication) {
        Long memberId = currentMemberIdOrNull(authentication);
        if (memberId == null) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        return members.findById(memberId).orElseThrow(() -> new MemberNotFoundException(memberId));
    }
}
