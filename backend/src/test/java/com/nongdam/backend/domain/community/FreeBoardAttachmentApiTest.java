package com.nongdam.backend.domain.community;

import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostImageRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostLikeRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.global.security.JwtTokenProvider;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class FreeBoardAttachmentApiTest {
    private static final Path STORAGE_DIRECTORY;

    static {
        try {
            STORAGE_DIRECTORY = Files.createTempDirectory("nongdam-attachment-test-");
        } catch (Exception e) {
            throw new ExceptionInInitializerError(e);
        }
    }

    @DynamicPropertySource
    static void storageProperties(DynamicPropertyRegistry registry) {
        registry.add("file.storage-dir", () -> STORAGE_DIRECTORY.toString());
    }

    @Autowired MockMvc mockMvc;
    @Autowired tools.jackson.databind.ObjectMapper objectMapper;
    @Autowired JwtTokenProvider jwtTokenProvider;
    @Autowired MemberRepository memberRepository;
    @Autowired FreeBoardPostRepository postRepository;
    @Autowired FreeBoardPostImageRepository imageRepository;
    @Autowired FreeBoardCommentRepository commentRepository;
    @Autowired FreeBoardPostLikeRepository likeRepository;

    private Member owner;

    @BeforeEach
    void setUp() {
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
        owner = memberRepository.save(Member.builder()
                .email("attachment-owner@test.com")
                .password("encoded")
                .nickname("첨부작성자")
                .role(MemberRole.USER)
                .build());
    }

    @AfterEach
    void tearDown() {
        likeRepository.deleteAll();
        commentRepository.deleteAll();
        postRepository.deleteAll();
        memberRepository.deleteAll();
    }

    @Test
    void multipartPostStoresImageAndReturnsPublicUrl() throws Exception {
        MockMultipartFile post = postPart("첨부 테스트 게시글", "이미지가 포함된 게시글 본문입니다.");
        MockMultipartFile image = new MockMultipartFile(
                "images", "sample.png", "image/png", pngBytes());

        mockMvc.perform(multipart("/api/v1/free-posts")
                        .file(post)
                        .file(image)
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.imageUrls[0]").value(org.hamcrest.Matchers.startsWith("/uploads/")))
                .andExpect(jsonPath("$.imageUrls.length()").value(1));

        var savedImage = imageRepository.findAll().getFirst();
        String storedName = savedImage.getUrl().substring("/uploads/".length());
        org.junit.jupiter.api.Assertions.assertTrue(Files.exists(STORAGE_DIRECTORY.resolve(storedName)));
    }

    @Test
    void mismatchedImageSignatureIsRejected() throws Exception {
        MockMultipartFile post = postPart("잘못된 이미지", "이미지 시그니처를 검증하는 게시글입니다.");
        MockMultipartFile image = new MockMultipartFile(
                "images", "not-really-png.png", "image/png", "GIF89a-invalid".getBytes());

        mockMvc.perform(multipart("/api/v1/free-posts")
                        .file(post)
                        .file(image)
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isBadRequest());
    }

    @Test
    void renamedMarkdownAndExecutableFilesAreRejected() throws Exception {
        MockMultipartFile markdownRenamedAsPng = new MockMultipartFile(
                "images", "notes.png", "image/png", "# 개인 메모\n이것은 이미지가 아닙니다.".getBytes());
        MockMultipartFile executableRenamedAsJpeg = new MockMultipartFile(
                "images", "installer.jpg", "image/jpeg", new byte[]{'M', 'Z', 0x00, 0x01, 0x02});

        mockMvc.perform(multipart("/api/v1/free-posts")
                        .file(postPart("확장자 위장 테스트 1", "이미지 파일 위장 여부를 검사합니다."))
                        .file(markdownRenamedAsPng)
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isBadRequest());

        mockMvc.perform(multipart("/api/v1/free-posts")
                        .file(postPart("확장자 위장 테스트 2", "실행 파일 위장 여부를 검사합니다."))
                        .file(executableRenamedAsJpeg)
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isBadRequest());
    }

    @Test
    void moreThanThreeImagesAreRejected() throws Exception {
        MockMultipartFile first = image("one.png");
        MockMultipartFile second = image("two.png");
        MockMultipartFile third = image("three.png");
        MockMultipartFile fourth = image("four.png");

        mockMvc.perform(multipart("/api/v1/free-posts")
                        .file(postPart("첨부 개수 테스트", "게시글당 첨부 가능 개수를 검증합니다."))
                        .file(first).file(second).file(third).file(fourth)
                        .header("Authorization", "Bearer " + tokenFor(owner)))
                .andExpect(status().isBadRequest());
    }

    private MockMultipartFile postPart(String title, String content) throws Exception {
        return new MockMultipartFile(
                "post", "post.json", "application/json",
                objectMapper.writeValueAsBytes(Map.of("title", title, "content", content)));
    }

    private String tokenFor(Member member) {
        return jwtTokenProvider.createToken(member);
    }

    private byte[] pngBytes() {
        return new byte[]{
                (byte) 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A,
                0x00, 0x00, 0x00, 0x00
        };
    }

    private MockMultipartFile image(String filename) {
        return new MockMultipartFile("images", filename, "image/png", pngBytes());
    }
}
