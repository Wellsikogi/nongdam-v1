package com.nongdam.backend.domain.community.controller;

import com.nongdam.backend.domain.community.dto.FreeBoardCommentRequest;
import com.nongdam.backend.domain.community.dto.FreeBoardCommentResponse;
import com.nongdam.backend.domain.community.service.FreeBoardService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.Authentication;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/free-comments")
@RequiredArgsConstructor
public class FreeBoardCommentController {
    private final FreeBoardService freeBoardService;

    @PatchMapping("/{commentId}")
    public ResponseEntity<FreeBoardCommentResponse> updateComment(
            @PathVariable Long commentId,
            @Valid @RequestBody FreeBoardCommentRequest request,
            Authentication authentication) {
        return ResponseEntity.ok(freeBoardService.updateComment(commentId, request, authentication));
    }

    @DeleteMapping("/{commentId}")
    public ResponseEntity<Void> deleteComment(
            @PathVariable Long commentId,
            Authentication authentication) {
        freeBoardService.deleteComment(commentId, authentication);
        return ResponseEntity.noContent().build();
    }
}
