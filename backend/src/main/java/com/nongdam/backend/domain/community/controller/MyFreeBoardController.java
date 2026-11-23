package com.nongdam.backend.domain.community.controller;

import com.nongdam.backend.domain.community.dto.FreeBoardPostPageResponse;
import com.nongdam.backend.domain.community.service.FreeBoardService;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * 마이페이지에서 쓰는 "내" 기준 자유게시판 조회.
 * `/api/v1/free-posts` 는 게시판 전체를 다루는 공개 목록이라, 로그인 사용자 본인 것만
 * 내려주는 조회는 `/api/v1/me` 아래로 분리한다
 * (계약: docs/mypage/MYPAGE_BE_SPEC.md 4-1).
 *
 * SecurityConfig 의 `anyRequest().authenticated()` 에 걸려 인증이 필수다.
 */
@RestController
@RequestMapping("/api/v1/me")
@RequiredArgsConstructor
public class MyFreeBoardController {

    private final FreeBoardService freeBoardService;

    /** 좋아요한 자유게시판 글(글 작성일 최신순). page 는 1부터 시작한다. */
    @GetMapping("/liked-free-posts")
    public ResponseEntity<FreeBoardPostPageResponse> getLikedFreePosts(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "20") int size,
            Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.getLikedPosts(page, size, authentication));
    }
}
