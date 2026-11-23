package com.nongdam.backend.domain.community.controller;

import com.nongdam.backend.domain.community.dto.*;
import com.nongdam.backend.domain.community.service.FreeBoardService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;

import java.util.List;

@RestController
@RequestMapping("/api/v1/free-posts")
@RequiredArgsConstructor
public class FreeBoardController {
    private final FreeBoardService freeBoardService;

    /**
     * 목록 조회 — sort/page/size/field/q 를 FreeBoardPostSearchRequest 로 받는다.
     * 응답은 배열이 아니라 페이지 봉투(items + 총 개수/총 페이지)다.
     */
    @GetMapping
    public ResponseEntity<FreeBoardPostPageResponse> getPosts(
            @ModelAttribute FreeBoardPostSearchRequest request,
            Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.getPosts(request, authentication));
    }
    @GetMapping("/{postId}")
    public ResponseEntity<FreeBoardPostResponse> getPost(@PathVariable Long postId,
                                                         Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.getPost(postId, authentication));
    }
    @PostMapping(consumes = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<FreeBoardPostResponse> createPost(
            @Valid @RequestBody FreeBoardPostRequest request, Authentication authentication) {
        return ResponseEntity.status(HttpStatus.CREATED).body(freeBoardService.createPost(request, authentication));
    }
    @PostMapping(consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<FreeBoardPostResponse> createPostWithImages(
            @Valid @RequestPart("post") FreeBoardPostRequest request,
            @RequestPart(value = "images", required = false) List<MultipartFile> images,
            Authentication authentication) {
        return ResponseEntity.status(HttpStatus.CREATED)
                .body(freeBoardService.createPost(request, images, authentication));
    }
    @PatchMapping(value = "/{postId}", consumes = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<FreeBoardPostResponse> updatePost(
            @PathVariable Long postId, @Valid @RequestBody FreeBoardPostRequest request,
            Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.updatePost(postId, request, authentication));
    }
    @PatchMapping(value = "/{postId}", consumes = MediaType.MULTIPART_FORM_DATA_VALUE)
    public ResponseEntity<FreeBoardPostResponse> updatePostWithImages(
            @PathVariable Long postId, @Valid @RequestPart("post") FreeBoardPostRequest request,
            @RequestPart(value = "images", required = false) List<MultipartFile> images,
            Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.updatePost(postId, request, images, authentication));
    }
    @DeleteMapping("/{postId}")
    public ResponseEntity<Void> deletePost(@PathVariable Long postId, Authentication authentication) {
        freeBoardService.deletePost(postId, authentication); return ResponseEntity.noContent().build();
    }
    @PostMapping("/{postId}/like")
    public ResponseEntity<FreeBoardPostResponse> likePost(@PathVariable Long postId, Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.likePost(postId, authentication));
    }
    @DeleteMapping("/{postId}/like")
    public ResponseEntity<FreeBoardPostResponse> unlikePost(@PathVariable Long postId, Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.unlikePost(postId, authentication));
    }
    @GetMapping("/{postId}/comments")
    public ResponseEntity<List<FreeBoardCommentResponse>> getComments(
            @PathVariable Long postId, Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.getComments(postId, authentication));
    }
    @PostMapping("/{postId}/comments")
    public ResponseEntity<FreeBoardCommentResponse> createComment(
            @PathVariable Long postId, @Valid @RequestBody FreeBoardCommentRequest request,
            Authentication authentication) {
        return ResponseEntity.status(HttpStatus.CREATED).body(freeBoardService.createComment(postId, request, authentication));
    }
}
