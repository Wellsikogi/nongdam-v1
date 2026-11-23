package com.nongdam.backend.domain.member.dto;

import lombok.Builder;
import lombok.Getter;

import java.time.LocalDateTime;

@Getter
@Builder
public class MyCommentResponse {
    private String id;
    private String board;
    private String postId;
    private String postTitle;
    private String content;
    private LocalDateTime createdAt;
}
