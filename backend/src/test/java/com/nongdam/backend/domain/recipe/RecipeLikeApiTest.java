package com.nongdam.backend.domain.recipe;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.repository.RecipeLikeRepository;
import com.nongdam.backend.domain.recipe.repository.RecipeRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.util.List;
import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 레시피 좋아요 — 자유게시판 좋아요와 같은 규약을 지키는지 본다.
 *
 * 특히 확인하는 것:
 *  - 누르면 likeCount 가 오르고 liked 가 true 로, 취소하면 되돌아온다
 *  - 두 번 누르기 · 안 누른 것 취소는 409
 *  - 비로그인은 좋아요를 못 누르고(보호 경로), 목록·상세의 liked 는 항상 false
 *  - 목록의 liked 는 "이 회원이" 누른 것만 true 다
 *  - /api/v1/me/liked-recipes 는 누른 시각 최신순이고, 비로그인은 막힌다
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class RecipeLikeApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired RecipeRepository recipeRepository;
    @Autowired RecipeLikeRepository likeRepository;

    private Member me;
    private Member other;
    private Recipe recipe;
    private Recipe another;

    @BeforeEach
    void setUp() {
        String salt = UUID.randomUUID().toString().substring(0, 8);
        me = memberRepository.save(Member.builder()
                .email("recipe-me-" + salt + "@test.com").password("encoded").nickname("좋아요러" + salt)
                .role(MemberRole.USER).build());
        other = memberRepository.save(Member.builder()
                .email("recipe-other-" + salt + "@test.com").password("encoded").nickname("구경꾼" + salt)
                .role(MemberRole.USER).build());
        recipe = recipeRepository.save(Recipe.builder()
                .title("양파장아찌").sourceName("TEST").sourceRef("like-" + salt + "-1").build());
        another = recipeRepository.save(Recipe.builder()
                .title("감자조림").sourceName("TEST").sourceRef("like-" + salt + "-2").build());
    }

    @AfterEach
    void tearDown() {
        // 이 테스트가 만든 것만 지운다 — 다른 테스트의 회원·레시피는 건드리지 않는다.
        likeRepository.deleteAll();
        recipeRepository.deleteAll(List.of(recipe, another));
        memberRepository.deleteAll(List.of(me, other));
    }

    private String bearer(Member member) {
        return "Bearer " + jwtTokenProvider.createToken(member);
    }

    @Test
    void likeThenUnlikeRoundTrip() throws Exception {
        mockMvc.perform(post("/api/v1/recipes/" + recipe.getId() + "/like")
                        .header("Authorization", bearer(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.liked").value(true))
                .andExpect(jsonPath("$.likeCount").value(1));

        // 내가 보면 눌린 상태, 남이 보면(비로그인) 안 눌린 상태 — 수는 같다
        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()).header("Authorization", bearer(me)))
                .andExpect(jsonPath("$.liked").value(true))
                .andExpect(jsonPath("$.likeCount").value(1));
        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()))
                .andExpect(jsonPath("$.liked").value(false))
                .andExpect(jsonPath("$.likeCount").value(1));

        // 두 번 누르기는 409 — 수가 두 번 오르면 안 된다
        mockMvc.perform(post("/api/v1/recipes/" + recipe.getId() + "/like")
                        .header("Authorization", bearer(me)))
                .andExpect(status().isConflict());

        mockMvc.perform(delete("/api/v1/recipes/" + recipe.getId() + "/like")
                        .header("Authorization", bearer(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.liked").value(false))
                .andExpect(jsonPath("$.likeCount").value(0));

        mockMvc.perform(delete("/api/v1/recipes/" + recipe.getId() + "/like")
                        .header("Authorization", bearer(me)))
                .andExpect(status().isConflict());
    }

    @Test
    void anonymousCannotLike() throws Exception {
        // 보호 경로라 Security 가 먼저 막고, 비로그인은 401 로 안내한다.
        mockMvc.perform(post("/api/v1/recipes/" + recipe.getId() + "/like"))
                .andExpect(status().isUnauthorized());
        mockMvc.perform(get("/api/v1/recipes/" + recipe.getId()))
                .andExpect(jsonPath("$.likeCount").value(0));
    }

    @Test
    void listMarksOnlyMyLikes() throws Exception {
        mockMvc.perform(post("/api/v1/recipes/" + recipe.getId() + "/like").header("Authorization", bearer(me)))
                .andExpect(status().isOk());

        // 기본 정렬이 좋아요순이라 내가 누른 레시피가 맨 앞에 온다
        mockMvc.perform(get("/api/v1/recipes").param("size", "200").header("Authorization", bearer(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.items[0].recipeId").value(recipe.getId().intValue()))
                .andExpect(jsonPath("$.items[0].liked").value(true))
                .andExpect(jsonPath("$.items[1].liked").value(false));

        // 다른 회원에게는 눌린 것이 없다
        mockMvc.perform(get("/api/v1/recipes").param("size", "200").header("Authorization", bearer(other)))
                .andExpect(jsonPath("$.items[0].recipeId").value(recipe.getId().intValue()))
                .andExpect(jsonPath("$.items[0].liked").value(false))
                .andExpect(jsonPath("$.items[0].likeCount").value(1));

        // 비로그인도 false
        mockMvc.perform(get("/api/v1/recipes").param("size", "200"))
                .andExpect(jsonPath("$.items[0].liked").value(false));
    }

    @Test
    void myLikedRecipesAreNewestLikedFirst() throws Exception {
        mockMvc.perform(post("/api/v1/recipes/" + recipe.getId() + "/like").header("Authorization", bearer(me)))
                .andExpect(status().isOk());
        mockMvc.perform(post("/api/v1/recipes/" + another.getId() + "/like").header("Authorization", bearer(me)))
                .andExpect(status().isOk());

        mockMvc.perform(get("/api/v1/me/liked-recipes").header("Authorization", bearer(me)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(2))
                .andExpect(jsonPath("$.items[0].title").value("감자조림"))
                .andExpect(jsonPath("$.items[0].liked").value(true))
                .andExpect(jsonPath("$.items[1].title").value("양파장아찌"));

        // 다른 회원의 목록은 비어 있고, 비로그인은 막힌다
        mockMvc.perform(get("/api/v1/me/liked-recipes").header("Authorization", bearer(other)))
                .andExpect(jsonPath("$.totalElements").value(0));
        mockMvc.perform(get("/api/v1/me/liked-recipes"))
                .andExpect(status().is4xxClientError());
    }
}
