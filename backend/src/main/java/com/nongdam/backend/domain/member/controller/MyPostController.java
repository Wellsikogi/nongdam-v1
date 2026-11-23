package com.nongdam.backend.domain.member.controller;

import com.nongdam.backend.domain.community.dto.FreeBoardPostPageResponse;
import com.nongdam.backend.domain.member.service.MemberActivityService;
import com.nongdam.backend.domain.suggestion.dto.SuggestionResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/** 로그인 회원의 게시글 활동 조회 API. */
@RestController
@RequestMapping("/api/v1/me")
@RequiredArgsConstructor
public class MyPostController {

    private final MemberActivityService memberActivityService;

    @GetMapping("/free-posts")
    public ResponseEntity<FreeBoardPostPageResponse> getMyFreePosts(
            @RequestParam(defaultValue = "1") int page,
            @RequestParam(defaultValue = "5") int size,
            Authentication authentication) {
        return ResponseEntity.ok(memberActivityService.getMyFreePosts(page, size, authentication));
    }

    @GetMapping("/suggestions")
    public ResponseEntity<List<SuggestionResponse>> getMySuggestions(Authentication authentication) {
        return ResponseEntity.ok(memberActivityService.getMySuggestions(authentication));
    }
}
