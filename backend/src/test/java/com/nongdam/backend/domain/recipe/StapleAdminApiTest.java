package com.nongdam.backend.domain.recipe;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.entity.RecipeIngredient;
import com.nongdam.backend.domain.recipe.repository.RecipeIngredientRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeRepository;
import com.nongdam.backend.domain.recipe.repository.StapleItemRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.math.BigDecimal;
import java.util.List;
import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 공산품 단가표 관리 API.
 *
 * 특히 확인하는 것:
 *  - USER 는 못 들어간다
 *  - 항목을 만들면 이름·별칭이 같은 안 붙은 재료가 곧바로 연결되고, 단가가 있으면 레시피 응답에 고정가가 뜬다
 *  - 단가를 고치면 저장된 값 없이도 다음 조회부터 바뀐다 (읽을 때 계산)
 *  - 매핑은 공백 뺀 완전 일치다 — '국간장' 이 '간장' 별칭에 붙지 않는다
 *  - 이름 중복 409, 기준값 오류 400
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class StapleAdminApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired RecipeRepository recipeRepository;
    @Autowired RecipeIngredientRepository ingredientRepository;
    @Autowired StapleItemRepository stapleRepository;

    private Member admin;
    private Member user;
    private Recipe recipe;
    private String salt;

    @BeforeEach
    void setUp() {
        salt = UUID.randomUUID().toString().substring(0, 8);
        admin = memberRepository.save(Member.builder()
                .email("staple-admin-" + salt + "@test.com").password("encoded").nickname("단가관리자" + salt)
                .role(MemberRole.ADMIN).build());
        user = memberRepository.save(Member.builder()
                .email("staple-user-" + salt + "@test.com").password("encoded").nickname("일반인" + salt)
                .role(MemberRole.USER).build());
        recipe = recipeRepository.save(Recipe.builder()
                .title("굴소스 볶음").sourceName("TEST").sourceRef("stp-" + salt).build());
        ingredientRepository.saveAll(List.of(
                // 단가표에 아직 없는 이름 — 항목이 생기면 별칭으로 붙어야 한다 ("오이스터 소스" 는 공백이 있어도)
                RecipeIngredient.builder().recipe(recipe).label("오이스터 소스").amountText("1숟가락")
                        .amountGram(new BigDecimal("15.00")).isMain(false).sortOrder(1).build(),
                // 부분 일치로 붙으면 안 되는 이름
                RecipeIngredient.builder().recipe(recipe).label("굴소스맛 라면").amountText("1개")
                        .isMain(false).sortOrder(2).build()));
    }

    @AfterEach
    void tearDown() {
        ingredientRepository.deleteAll(ingredientRepository.findAll().stream()
                .filter(i -> i.getRecipe().getId().equals(recipe.getId())).toList());
        recipeRepository.delete(recipe);
        stapleRepository.deleteAll(stapleRepository.findAll().stream()
                .filter(s -> s.getName().startsWith("테스트")).toList());
        memberRepository.deleteAll(List.of(admin, user));
    }

    private String bearer(Member member) {
        return "Bearer " + jwtTokenProvider.createToken(member);
    }

    private String body(String name, String aliases, String basis, Integer price) {
        return "{\"name\":\"" + name + "\",\"aliases\":" + (aliases == null ? "null" : "\"" + aliases + "\"")
                + ",\"priceBasis\":\"" + basis + "\",\"pricePerBasis\":" + price + "}";
    }

    @Test
    void onlyAdminsCanManageStaples() throws Exception {
        mockMvc.perform(get("/api/v1/admin/staples")).andExpect(status().is4xxClientError());
        mockMvc.perform(get("/api/v1/admin/staples").header("Authorization", bearer(user)))
                .andExpect(status().isForbidden());
        mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(user))
                        .contentType(MediaType.APPLICATION_JSON).content(body("테스트굴소스", null, "L", 6000)))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/api/v1/admin/staples").header("Authorization", bearer(admin)))
                .andExpect(status().isOk());
    }

    @Test
    void creatingAnItemMapsMatchingIngredientsAndPricesThem() throws Exception {
        String name = "테스트굴소스" + salt;
        mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body(name, "오이스터소스, 굴 소스", "L", 6000)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.name").value(name))
                .andExpect(jsonPath("$.priceBasis").value("L"))
                .andExpect(jsonPath("$.pricePerBasis").value(6000))
                // 만든 순간 '오이스터 소스' 한 줄이 붙었다. '굴소스맛 라면' 은 부분 일치라 붙지 않는다.
                .andExpect(jsonPath("$.usageCount").value(1));

        // 레시피 응답에 고정가가 뜬다: 15g / 1000 × 6000 = 90원
        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()))
                .andExpect(jsonPath("$.ingredients[0].stapleName").value(name))
                .andExpect(jsonPath("$.ingredients[0].fixedCostKrw").value(90))
                .andExpect(jsonPath("$.ingredients[1].stapleName").isEmpty())
                .andExpect(jsonPath("$.ingredients[1].fixedCostKrw").isEmpty());

        // 목록은 사용 횟수 많은 순이고 우리 항목이 들어 있다
        mockMvc.perform(get("/api/v1/admin/staples").header("Authorization", bearer(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$[?(@.name == '" + name + "')].usageCount").value(1));

        // 같은 이름은 409
        mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body(name, null, "L", 1)))
                .andExpect(status().isConflict());
    }

    @Test
    void changingThePriceChangesTheFixedCostOnNextRead() throws Exception {
        String name = "테스트굴소스" + salt;
        String created = mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body(name, "오이스터소스", "L", 6000)))
                .andExpect(status().isCreated())
                .andReturn().getResponse().getContentAsString();
        String id = created.replaceAll(".*\"stapleId\":(\\d+).*", "$1");

        mockMvc.perform(put("/api/v1/admin/staples/" + id).header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body(name, "오이스터소스", "L", 8000)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.pricePerBasis").value(8000));

        // 15 / 1000 × 8000 = 120 — 저장된 값이 아니라 읽을 때 계산되므로 바로 바뀐다
        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()))
                .andExpect(jsonPath("$.ingredients[0].fixedCostKrw").value(120));

        // 단가를 지우면(null) 고정가도 사라진다
        mockMvc.perform(put("/api/v1/admin/staples/" + id).header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body(name, "오이스터소스", "L", null)))
                .andExpect(status().isOk());
        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()))
                .andExpect(jsonPath("$.ingredients[0].fixedCostKrw").isEmpty());

        // 다시 매핑은 새로 붙일 것이 없으면 0
        mockMvc.perform(post("/api/v1/admin/staples/remap").header("Authorization", bearer(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.attached").value(0));
    }

    @Test
    void invalidInputIsRejected() throws Exception {
        mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body("테스트X" + salt, null, "ML", 100)))
                .andExpect(status().isBadRequest());
        mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body("테스트Y" + salt, null, "KG", -5)))
                .andExpect(status().isBadRequest());
        mockMvc.perform(post("/api/v1/admin/staples").header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON).content(body("  ", null, "KG", 100)))
                .andExpect(status().isBadRequest());
    }
}
