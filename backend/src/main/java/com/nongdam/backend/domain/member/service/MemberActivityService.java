package com.nongdam.backend.domain.member.service;

import com.nongdam.backend.domain.community.dto.FreeBoardPostPageResponse;
import com.nongdam.backend.domain.community.dto.FreeBoardPostResponse;
import com.nongdam.backend.domain.community.entity.FreeBoardComment;
import com.nongdam.backend.domain.community.entity.FreeBoardPost;
import com.nongdam.backend.domain.community.repository.FreeBoardCommentRepository;
import com.nongdam.backend.domain.community.repository.FreeBoardPostRepository;
import com.nongdam.backend.domain.member.dto.MyCommentResponse;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.suggestion.dto.SuggestionResponse;
import com.nongdam.backend.domain.suggestion.entity.Suggestion;
import com.nongdam.backend.domain.suggestion.repository.SuggestionCommentRepository;
import com.nongdam.backend.domain.suggestion.repository.SuggestionRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class MemberActivityService {

    private final MemberRepository memberRepository;
    private final FreeBoardPostRepository postRepository;
    private final FreeBoardCommentRepository freeCommentRepository;
    private final SuggestionRepository suggestionRepository;
    private final SuggestionCommentRepository suggestionCommentRepository;

    public FreeBoardPostPageResponse getMyFreePosts(int page, int size, Authentication authentication) {
        Member member = currentMember(authentication);
        int safePage = Math.max(1, page);
        int safeSize = clamp(size, 50);
        Page<FreeBoardPost> result = postRepository.findAllByMemberIdOrderByUpdatedAtDesc(
                member.getId(), PageRequest.of(safePage - 1, safeSize));

        return FreeBoardPostPageResponse.builder()
                .items(result.getContent().stream()
                        .map(post -> FreeBoardPostResponse.from(post, false))
                        .toList())
                .page(safePage)
                .size(safeSize)
                .totalElements(result.getTotalElements())
                .totalPages(result.getTotalPages())
                .build();
    }

    public List<SuggestionResponse> getMySuggestions(Authentication authentication) {
        Member member = currentMember(authentication);
        return suggestionRepository.findAllByMemberIdOrderByCreatedAtDesc(member.getId()).stream()
                .map(suggestion -> SuggestionResponse.from(
                        suggestion,
                        suggestionCommentRepository.existsBySuggestionIdAndAuthorType(
                                suggestion.getId(),
                                com.nongdam.backend.domain.suggestion.entity.SuggestionCommentAuthorType.ADMIN)))
                .toList();
    }

    public List<MyCommentResponse> getMyComments(Authentication authentication) {
        Member member = currentMember(authentication);
        List<MyCommentResponse> result = new ArrayList<>();

        freeCommentRepository.findAllByMemberIdOrderByCreatedAtDesc(member.getId()).stream()
                .map(this::toFreeComment)
                .forEach(result::add);
        suggestionCommentRepository.findAllByMemberIdOrderByCreatedAtDesc(member.getId()).stream()
                .map(this::toSuggestionComment)
                .forEach(result::add);

        return result.stream()
                .sorted(Comparator.comparing(MyCommentResponse::getCreatedAt,
                        Comparator.nullsLast(Comparator.reverseOrder())))
                .toList();
    }

    private MyCommentResponse toFreeComment(FreeBoardComment comment) {
        return MyCommentResponse.builder()
                .id(String.valueOf(comment.getId()))
                .board("free")
                .postId(String.valueOf(comment.getPost().getId()))
                .postTitle(comment.getPost().getTitle())
                .content(comment.getContent())
                .createdAt(comment.getCreatedAt())
                .build();
    }

    private MyCommentResponse toSuggestionComment(
            com.nongdam.backend.domain.suggestion.entity.SuggestionComment comment) {
        Suggestion suggestion = comment.getSuggestion();
        return MyCommentResponse.builder()
                .id(String.valueOf(comment.getId()))
                .board("suggestion")
                .postId(String.valueOf(suggestion.getId()))
                .postTitle(suggestion.getTitle())
                .content(comment.getContent())
                .createdAt(comment.getCreatedAt())
                .build();
    }

    private Member currentMember(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        return memberRepository.findByIdAndIsDeletedFalse(memberId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED, "회원 정보를 찾을 수 없습니다."));
    }

    private int clamp(int value, int max) {
        return Math.max(1, Math.min(value, max));
    }
}
