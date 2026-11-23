package com.nongdam.backend.domain.recipe;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.recipe.entity.Recipe;
import com.nongdam.backend.domain.recipe.repository.RecipeRepository;
import com.nongdam.backend.domain.recipe.service.RecipeService;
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

import java.util.List;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.patch;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * 관리자 검수 API.
 *
 * 특히 확인하는 것:
 *  - USER · 비로그인은 /api/v1/admin/recipes 에 못 들어간다
 *  - '검수 필요' = 메모가 있거나 영상이 없는 것. 필터 4종이 각각 맞게 거른다
 *  - PATCH 는 부분 수정 — null 은 그대로, 빈 문자열은 지운다
 *  - 유튜브 URL 을 붙이면 11자 ID 로 바뀌어 저장되고, 이상한 값은 400 이다
 *  - 숨김을 풀면 공개 목록에 바로 나타난다
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class RecipeAdminApiTest {

    @Autowired MockMvc mockMvc;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired RecipeRepository recipeRepository;

    private Member admin;
    private Member user;
    private Recipe fine;        // 영상 있음 · 메모 없음 · 노출
    private Recipe noVideo;     // 영상 없음 · 메모 있음 · 노출
    private Recipe hidden;      // 영상 있음 · 메모 있음 · 숨김

    @BeforeEach
    void setUp() {
        String salt = UUID.randomUUID().toString().substring(0, 8);
        admin = memberRepository.save(Member.builder()
                .email("recipe-admin-" + salt + "@test.com").password("encoded").nickname("검수자" + salt)
                .role(MemberRole.ADMIN).build());
        user = memberRepository.save(Member.builder()
                .email("recipe-user-" + salt + "@test.com").password("encoded").nickname("일반인" + salt)
                .role(MemberRole.USER).build());
        fine = recipeRepository.save(Recipe.builder()
                .title("양파장아찌").youtubeVideoId("J4vEoFVcguw")
                .sourceName("TEST").sourceRef("adm-" + salt + "-1").build());
        noVideo = recipeRepository.save(Recipe.builder()
                .title("감자조림").reviewNote("영상 없음 — 유튜브 매칭 실패")
                .sourceName("TEST").sourceRef("adm-" + salt + "-2").build());
        hidden = recipeRepository.save(Recipe.builder()
                .title("시금치나물").youtubeVideoId("w9cV4eGdT5Y").isActive(false)
                .reviewNote("영상 매칭 신뢰도 중간 — 영상이 맞는지 확인")
                .sourceName("TEST").sourceRef("adm-" + salt + "-3").build());
    }

    @AfterEach
    void tearDown() {
        recipeRepository.deleteAll(List.of(fine, noVideo, hidden));
        memberRepository.deleteAll(List.of(admin, user));
    }

    private String bearer(Member member) {
        return "Bearer " + jwtTokenProvider.createToken(member);
    }

    @Test
    void onlyAdminsCanEnter() throws Exception {
        mockMvc.perform(get("/api/v1/admin/recipes"))
                .andExpect(status().is4xxClientError());
        mockMvc.perform(get("/api/v1/admin/recipes").header("Authorization", bearer(user)))
                .andExpect(status().isForbidden());
        mockMvc.perform(patch("/api/v1/admin/recipes/" + hidden.getId())
                        .header("Authorization", bearer(user))
                        .contentType(MediaType.APPLICATION_JSON).content("{\"isActive\":true}"))
                .andExpect(status().isForbidden());
        // 일반 회원의 시도는 아무것도 바꾸지 못했다
        assertThat(recipeRepository.findById(hidden.getId()).orElseThrow().isActive()).isFalse();

        mockMvc.perform(get("/api/v1/admin/recipes").header("Authorization", bearer(admin)))
                .andExpect(status().isOk());
    }

    @Test
    void filtersPickTheRightRecipes() throws Exception {
        // 기본은 '검수 필요' — 영상 없는 것과 메모 있는 것. fine 은 빠진다.
        mockMvc.perform(get("/api/v1/admin/recipes").header("Authorization", bearer(admin)))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.totalElements").value(2))
                .andExpect(jsonPath("$.items[0].title").value("감자조림"))
                .andExpect(jsonPath("$.items[0].reviewNote").value("영상 없음 — 유튜브 매칭 실패"))
                .andExpect(jsonPath("$.items[1].title").value("시금치나물"))
                .andExpect(jsonPath("$.items[1].active").value(false));

        mockMvc.perform(get("/api/v1/admin/recipes").param("filter", "no-video").header("Authorization", bearer(admin)))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("감자조림"));
        mockMvc.perform(get("/api/v1/admin/recipes").param("filter", "inactive").header("Authorization", bearer(admin)))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("시금치나물"));
        mockMvc.perform(get("/api/v1/admin/recipes").param("filter", "all").header("Authorization", bearer(admin)))
                .andExpect(jsonPath("$.totalElements").value(3));
        mockMvc.perform(get("/api/v1/admin/recipes").param("filter", "all").param("q", "장아찌")
                        .header("Authorization", bearer(admin)))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("양파장아찌"));
        mockMvc.perform(get("/api/v1/admin/recipes").param("filter", "whatever").header("Authorization", bearer(admin)))
                .andExpect(status().isBadRequest());
    }

    @Test
    void patchIsPartialAndEmptyStringClears() throws Exception {
        // 숨김 해제 + 검수 완료(메모 지움). 제목·영상은 건드리지 않았으니 그대로여야 한다.
        mockMvc.perform(patch("/api/v1/admin/recipes/" + hidden.getId())
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"isActive\":true,\"reviewNote\":\"\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.active").value(true))
                .andExpect(jsonPath("$.reviewNote").isEmpty())
                .andExpect(jsonPath("$.title").value("시금치나물"))
                .andExpect(jsonPath("$.youtubeVideoId").value("w9cV4eGdT5Y"));

        // 공개 목록에 바로 나타난다
        mockMvc.perform(get("/api/v1/recipes").param("size", "200"))
                .andExpect(jsonPath("$.items[?(@.title == '시금치나물')]").isNotEmpty());

        // 검수 필요 목록에서는 빠진다 (메모 없고 영상 있음)
        mockMvc.perform(get("/api/v1/admin/recipes").header("Authorization", bearer(admin)))
                .andExpect(jsonPath("$.totalElements").value(1))
                .andExpect(jsonPath("$.items[0].title").value("감자조림"));
    }

    @Test
    void videoAcceptsUrlOrIdAndRejectsGarbage() throws Exception {
        mockMvc.perform(patch("/api/v1/admin/recipes/" + noVideo.getId())
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"youtubeVideoId\":\"https://www.youtube.com/shorts/pA-qmUsa0yk?feature=share\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.youtubeVideoId").value("pA-qmUsa0yk"));

        mockMvc.perform(patch("/api/v1/admin/recipes/" + noVideo.getId())
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"youtubeVideoId\":\"https://youtu.be/jypVMrPn50I\"}"))
                .andExpect(jsonPath("$.youtubeVideoId").value("jypVMrPn50I"));

        mockMvc.perform(patch("/api/v1/admin/recipes/" + noVideo.getId())
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"youtubeVideoId\":\"not a video\"}"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").exists());

        // 빈 문자열은 영상 없음으로
        mockMvc.perform(patch("/api/v1/admin/recipes/" + noVideo.getId())
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"youtubeVideoId\":\"\"}"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.youtubeVideoId").isEmpty());

        // 제목은 비울 수 없다
        mockMvc.perform(patch("/api/v1/admin/recipes/" + noVideo.getId())
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"title\":\"   \"}"))
                .andExpect(status().isBadRequest());

        mockMvc.perform(patch("/api/v1/admin/recipes/999999")
                        .header("Authorization", bearer(admin))
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"isActive\":false}"))
                .andExpect(status().isNotFound());
    }

    @Test
    void videoIdNormalizationCoversTheUsualUrlShapes() {
        assertThat(RecipeService.normalizeVideoId("J4vEoFVcguw")).isEqualTo("J4vEoFVcguw");
        assertThat(RecipeService.normalizeVideoId("https://www.youtube.com/watch?v=J4vEoFVcguw&t=10s")).isEqualTo("J4vEoFVcguw");
        assertThat(RecipeService.normalizeVideoId("https://www.youtube.com/watch?feature=share&v=J4vEoFVcguw")).isEqualTo("J4vEoFVcguw");
        assertThat(RecipeService.normalizeVideoId("https://youtube.com/embed/J4vEoFVcguw")).isEqualTo("J4vEoFVcguw");
        assertThat(RecipeService.normalizeVideoId("  ")).isNull();
        assertThatThrownBy(() -> RecipeService.normalizeVideoId("J4vEoFVcgu")) // 10자
                .isInstanceOf(IllegalArgumentException.class);
    }
}
