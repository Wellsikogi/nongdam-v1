package com.nongdam.backend.domain.recipe;

import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import com.nongdam.backend.domain.recipe.entity.RecipeTag;
import com.nongdam.backend.domain.recipe.entity.RecipeDefaultAmount;
import com.nongdam.backend.domain.recipe.entity.StapleItem;
import com.nongdam.backend.domain.recipe.repository.RecipeIngredientRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeTagRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeDefaultAmountRepository;
import com.nongdam.backend.domain.recipe.repository.StapleItemRepository;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 레시피 조회 API — 프론트 계약(frontend/src/api/recipes.ts)을 그대로 지키는지 본다.
 *
 * 특히 확인하는 것:
 *  - 재료의 itemId 가 product_id 가 아니라 <b>product_code</b> 다
 *  - amountGram 은 그램 그대로다 (kg 환산은 프론트 한 곳에서만)
 *  - 태그는 '#' 이 붙어 나간다
 *  - 숨긴(is_active=false) 레시피는 목록에서 빠지되 상세로는 읽힌다
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class RecipeApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired RecipeRepository recipeRepository;
    @Autowired RecipeIngredientRepository ingredientRepository;
    @Autowired RecipeTagRepository tagRepository;
    @Autowired ProductRepository productRepository;
    @Autowired StapleItemRepository stapleRepository;
    @Autowired RecipeDefaultAmountRepository defaultAmountRepository;

    private Product onion;
    private Product garlic;
    private Recipe shown;
    private Recipe hidden;

    @BeforeEach
    void setUp() {
        clean();
        onion = productRepository.save(Product.builder()
                .productCode("test_onion").name("테스트 양파").unit("1kg").build());
        garlic = productRepository.save(Product.builder()
                .productCode("test_garlic").name("테스트 마늘").unit("1kg").build());

        shown = recipeRepository.save(Recipe.builder()
                .title("양파장아찌").summary("1~2인분 기준")
                .youtubeVideoId("J4vEoFVcguw").videoDurationSec(61)
                .sourceName("TEST").sourceRef("1").sourceDate(LocalDate.of(2021, 8, 2))
                .likeCount(5).build());
        ingredientRepository.save(RecipeIngredient.builder()
                .recipe(shown).product(onion).label("양파")
                .amountText("3개 (1.5kg)").amountGram(new BigDecimal("1500.00")).sortOrder(1).build());
        ingredientRepository.save(RecipeIngredient.builder()
                .recipe(shown).product(garlic).label("깐마늘")
                .amountText("1숟가락").amountGram(new BigDecimal("10.00")).sortOrder(2).build());
        tagRepository.save(RecipeTag.builder().recipe(shown).tag("자취요리").sortOrder(1).build());

        hidden = recipeRepository.save(Recipe.builder()
                .title("숨긴 레시피").sourceName("TEST").sourceRef("2").isActive(false).build());
    }

    @AfterEach
    void tearDown() {
        clean();
    }

    private void clean() {
        defaultAmountRepository.deleteAll();
        ingredientRepository.deleteAll();
        tagRepository.deleteAll();
        recipeRepository.deleteAll();
        // 다른 테스트가 만든 품목·단가표는 건드리지 않는다 — 우리가 만든 것만 지운다.
        productRepository.deleteAll(productRepository.findAll().stream()
                .filter(p -> p.getProductCode().startsWith("test_")).toList());
        stapleRepository.deleteAll(stapleRepository.findAll().stream()
                .filter(s -> s.getName().startsWith("테스트")).toList());
    }

    @Test
    void trackedIngredientWithoutGramFallsBackToDefaultAmount() throws Exception {
        // 양파에만 기본 분량(½개 = 100g)을 둔다. 마늘은 기본값 없음.
        defaultAmountRepository.save(RecipeDefaultAmount.builder()
                .productId(onion.getId()).defaultGram(new BigDecimal("100.00")).defaultText("½개").build());
        ingredientRepository.saveAll(List.of(
                // 원문에 분량이 전혀 없는 고명 — 표기와 그램을 기본값으로 채우고 추정 표시
                RecipeIngredient.builder().recipe(shown).product(onion).label("양파 고명").sortOrder(3).build(),
                // 원문 표기는 있지만 그램을 못 낸 줄 — 표기는 원문 그대로, 그램만 기본값
                RecipeIngredient.builder().recipe(shown).product(onion).label("양파").amountText("약간").sortOrder(4).build(),
                // 기본값이 없는 품목 — null 그대로, 계산에서 빠진다
                RecipeIngredient.builder().recipe(shown).product(garlic).label("마늘 고명").sortOrder(5).build()));

        mockMvc.perform(get("/api/v1/recipes/" + shown.getId()))
                .andExpect(status().isOk())
                // 분량이 적힌 줄은 손대지 않는다
                .andExpect(jsonPath("$.ingredients[0].amountGram").value(1500.0))
                .andExpect(jsonPath("$.ingredients[0].estimated").value(false))
                .andExpect(jsonPath("$.ingredients[2].amountText").value("½개"))
                .andExpect(jsonPath("$.ingredients[2].amountGram").value(100.0))
                .andExpect(jsonPath("$.ingredients[2].estimated").value(true))
                .andExpect(jsonPath("$.ingredients[3].amountText").value("약간"))
                .andExpect(jsonPath("$.ingredients[3].amountGram").value(100.0))
                .andExpect(jsonPath("$.ingredients[3].estimated").value(true))
                .andExpect(jsonPath("$.ingredients[4].amountText").isEmpty())
                .andExpect(jsonPath("$.ingredients[4].amountGram").isEmpty())
                .andExpect(jsonPath("$.ingredients[4].estimated").value(false));
    }

    @Test
    void stapleWithPriceYieldsFixedCostAndWithoutPriceDoesNot() throws Exception {
        // 진간장 1L 4,000원 · 30ml 사용 -> 30/1000 × 4000 = 120원
        StapleItem soy = stapleRepository.save(StapleItem.builder()
                .name("테스트진간장").aliases("테스트간장").priceBasis("L").pricePerBasis(4000).build());
        StapleItem sugar = stapleRepository.save(StapleItem.builder()
                .name("테스트설탕").priceBasis("KG").build());        // 단가 미입력
        ingredientRepository.saveAll(List.of(
                RecipeIngredient.builder().recipe(shown).staple(soy).label("진간장").amountText("2숟가락")
                        .amountGram(new BigDecimal("30.00")).isMain(false).sortOrder(3).build(),
                RecipeIngredient.builder().recipe(shown).staple(sugar).label("설탕").amountText("1숟가락")
                        .amountGram(new BigDecimal("15.00")).isMain(false).sortOrder(4).build(),
                RecipeIngredient.builder().recipe(shown).staple(soy).label("간장")
                        .isMain(false).sortOrder(5).build()));            // 분량 없음

        mockMvc.perform(get("/api/v1/recipes/" + shown.getId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ingredients[2].stapleName").value("테스트진간장"))
                .andExpect(jsonPath("$.ingredients[2].fixedCostKrw").value(120))
                .andExpect(jsonPath("$.ingredients[2].itemId").isEmpty())
                // 단위: 단가 기준이 L 인 액체는 ml, 그 밖(KG 항목·36종·미매핑)은 g
                .andExpect(jsonPath("$.ingredients[2].unit").value("ml"))
                .andExpect(jsonPath("$.ingredients[3].unit").value("g"))
                .andExpect(jsonPath("$.ingredients[0].unit").value("g"))
                // 단가가 없으면 고정가도 없다 — 0 이 아니라 null
                .andExpect(jsonPath("$.ingredients[3].stapleName").value("테스트설탕"))
                .andExpect(jsonPath("$.ingredients[3].fixedCostKrw").isEmpty())
                // 분량이 없으면 단가가 있어도 계산할 수 없다
                .andExpect(jsonPath("$.ingredients[4].fixedCostKrw").isEmpty())
                // 시세 품목은 항상 null — 그쪽은 프론트가 시계열로 계산한다
                .andExpect(jsonPath("$.ingredients[0].itemId").value("test_onion"))
                .andExpect(jsonPath("$.ingredients[0].fixedCostKrw").isEmpty());
    }

    @Test
    void listReturnsActiveRecipesInFrontendContractShape() throws Exception {
        mockMvc.perform(get("/api/v1/recipes").param("page", "1").param("size", "20"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.page").value(1))
                .andExpect(jsonPath("$.size").value(20))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.totalPages").value(1))
                .andExpect(jsonPath("$.items.length()").value(1))
                .andExpect(jsonPath("$.items[0].recipeId").value(shown.getId().intValue()))
                .andExpect(jsonPath("$.items[0].title").value("양파장아찌"))
                .andExpect(jsonPath("$.items[0].youtubeVideoId").value("J4vEoFVcguw"))
                .andExpect(jsonPath("$.items[0].sourceDate").value("2021-08-02"))
                .andExpect(jsonPath("$.items[0].tags[0]").value("#자취요리"))
                .andExpect(jsonPath("$.items[0].ingredients.length()").value(2))
                .andExpect(jsonPath("$.items[0].ingredients[0].itemId").value("test_onion"))
                .andExpect(jsonPath("$.items[0].ingredients[0].amountText").value("3개 (1.5kg)"))
                .andExpect(jsonPath("$.items[0].ingredients[0].amountGram").value(1500.0))
                .andExpect(jsonPath("$.items[0].ingredients[1].label").value("깐마늘"))
                .andExpect(jsonPath("$.items[0].ingredients[1].sortOrder").value(2));
    }

    @Test
    void hiddenRecipeIsLeftOutOfTheListButReadableByDirectLink() throws Exception {
        mockMvc.perform(get("/api/v1/recipes/" + hidden.getId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.title").value("숨긴 레시피"))
                .andExpect(jsonPath("$.active").value(false))
                .andExpect(jsonPath("$.ingredients.length()").value(0))
                .andExpect(jsonPath("$.tags.length()").value(0));
    }

    @Test
    void unknownRecipeIs404WithMessage() throws Exception {
        mockMvc.perform(get("/api/v1/recipes/999999"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.message").exists());
    }

    @Test
    void pageSizeIsClampedToTheMaximum() throws Exception {
        mockMvc.perform(get("/api/v1/recipes").param("size", "9999"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.size").value(200));
    }

    @Test
    void listIsOrderedByLikesThenNewestSource() throws Exception {
        recipeRepository.save(Recipe.builder()
                .title("더 인기").sourceName("TEST").sourceRef("3")
                .sourceDate(LocalDate.of(2020, 1, 1)).likeCount(9).build());
        recipeRepository.save(Recipe.builder()
                .title("같은 인기, 더 최신").sourceName("TEST").sourceRef("4")
                .sourceDate(LocalDate.of(2026, 5, 10)).likeCount(5).build());
        recipeRepository.save(Recipe.builder()
                .title("날짜 없음").sourceName("MEMBER").likeCount(5).build());

        mockMvc.perform(get("/api/v1/recipes"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items.length()").value(4))
                .andExpect(jsonPath("$.items[0].title").value("더 인기"))
                .andExpect(jsonPath("$.items[1].title").value("같은 인기, 더 최신"))
                .andExpect(jsonPath("$.items[2].title").value("양파장아찌"))
                // 날짜가 없는 글은 같은 좋아요라도 뒤로 간다 (NULLS LAST)
                .andExpect(jsonPath("$.items[3].title").value("날짜 없음"));
    }

    @Test
    void ingredientsAreOrderedBySortOrderNotInsertionOrder() throws Exception {
        Recipe recipe = recipeRepository.save(Recipe.builder()
                .title("순서 확인").sourceName("TEST").sourceRef("5").build());
        ingredientRepository.saveAll(List.of(
                RecipeIngredient.builder().recipe(recipe).product(garlic).label("마늘").sortOrder(2).build(),
                RecipeIngredient.builder().recipe(recipe).product(onion).label("양파").sortOrder(1).build()));

        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ingredients[0].label").value("양파"))
                .andExpect(jsonPath("$.ingredients[1].label").value("마늘"))
                // 분량이 없는 재료는 null 로 나간다 — 0 이 아니다
                .andExpect(jsonPath("$.ingredients[0].amountGram").isEmpty());
    }

    @Test
    void seasoningsComeBackWithoutItemIdButKeepTheirPlace() throws Exception {
        // 조미료는 product 없이 저장된다 — 이름·분량·순서·소제목만 있다
        ingredientRepository.saveAll(List.of(
                RecipeIngredient.builder().recipe(shown).label("진간장").amountText("2숟가락")
                        .section("양념장").isMain(false).sortOrder(3).build(),
                RecipeIngredient.builder().recipe(shown).label("설탕").amountText("1숟가락")
                        .section("양념장").isMain(false).sortOrder(4).build()));

        mockMvc.perform(get("/api/v1/recipes/" + shown.getId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.ingredients.length()").value(4))
                .andExpect(jsonPath("$.ingredients[0].itemId").value("test_onion"))
                .andExpect(jsonPath("$.ingredients[2].itemId").isEmpty())
                .andExpect(jsonPath("$.ingredients[2].label").value("진간장"))
                .andExpect(jsonPath("$.ingredients[2].amountText").value("2숟가락"))
                .andExpect(jsonPath("$.ingredients[2].section").value("양념장"))
                .andExpect(jsonPath("$.ingredients[2].amountGram").isEmpty())
                .andExpect(jsonPath("$.ingredients[3].label").value("설탕"));

        // 품목 필터는 여전히 36종 코드로만 건다 — 조미료 이름으로는 못 찾는다
        mockMvc.perform(get("/api/v1/recipes").param("itemId", "진간장"))
                .andExpect(jsonPath("$.totalElements").value(0));
    }

    @Test
    void openingTheDetailIncrementsViewCount() throws Exception {
        mockMvc.perform(get("/api/v1/recipes/" + shown.getId()))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.viewCount").value(1));
        mockMvc.perform(get("/api/v1/recipes/" + shown.getId()))
                .andExpect(jsonPath("$.viewCount").value(2));
        // 목록을 읽는 것은 조회가 아니다
        mockMvc.perform(get("/api/v1/recipes"))
                .andExpect(jsonPath("$.items[0].viewCount").value(2));
    }

    @Test
    void listCanBeFilteredByProductCode() throws Exception {
        Product potato = productRepository.save(Product.builder()
                .productCode("test_potato").name("테스트 감자").unit("1kg").build());
        Recipe potatoOnly = recipeRepository.save(Recipe.builder()
                .title("감자조림").sourceName("TEST").sourceRef("6").build());
        ingredientRepository.save(RecipeIngredient.builder()
                .recipe(potatoOnly).product(potato).label("감자").sortOrder(1).build());

        // itemId 는 product_id 가 아니라 프론트 품목 코드(product_code)다
        mockMvc.perform(get("/api/v1/recipes").param("itemId", "test_onion"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("양파장아찌"));
        mockMvc.perform(get("/api/v1/recipes").param("itemId", "test_potato"))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("감자조림"));
        mockMvc.perform(get("/api/v1/recipes").param("itemId", "no_such_code"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(0));
    }
}
