package com.nongdam.backend.domain.member.controller;

import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.member.dto.MyCommentResponse;
import com.nongdam.backend.domain.member.service.MemberService;
import com.nongdam.backend.domain.suggestion.repository.SuggestionCommentRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.transaction.annotation.Transactional;

import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;

@RestController
@RequestMapping("/api/v1/me")
@RequiredArgsConstructor
public class MyActivityController {
    private final MemberService memberService;
    private final FreeBoardCommentRepository freeBoardCommentRepository;
    private final SuggestionCommentRepository suggestionCommentRepository;

    @GetMapping("/comments")
    @Transactional(readOnly = true)
    public ResponseEntity<List<MyCommentResponse>> getMyComments(Authentication authentication) {
        Long memberId = memberService.current(authentication).getId();

        Stream<MyCommentResponse> freeComments = freeBoardCommentRepository
                .findAllByMemberIdOrderByCreatedAtDesc(memberId)
                .stream()
                .map(comment -> MyCommentResponse.builder()
                        .id(String.valueOf(comment.getId()))
                        .board("free")
                        .postId(String.valueOf(comment.getPost().getId()))
                        .postTitle(comment.getPost().getTitle())
                        .content(comment.getContent())
                        .createdAt(comment.getCreatedAt())
                        .build());

        Stream<MyCommentResponse> suggestionComments = suggestionCommentRepository
                .findAllByMemberIdOrderByCreatedAtDesc(memberId)
                .stream()
                .map(comment -> MyCommentResponse.builder()
                        .id(String.valueOf(comment.getId()))
                        .board("suggestion")
                        .postId(String.valueOf(comment.getSuggestion().getId()))
                        .postTitle(comment.getSuggestion().getTitle())
                        .content(comment.getContent())
                        .createdAt(comment.getCreatedAt())
                        .build());

        List<MyCommentResponse> result = Stream.concat(freeComments, suggestionComments)
                .sorted(Comparator.comparing(MyCommentResponse::getCreatedAt).reversed())
                .toList();
        return ResponseEntity.ok(result);
    }
}
