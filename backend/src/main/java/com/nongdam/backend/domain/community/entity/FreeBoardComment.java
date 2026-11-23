package com.nongdam.backend.domain.community.entity;

import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*;
import lombok.*;

import java.time.LocalDateTime;

@Entity
@Table(name = "free_board_comments")
@Getter @NoArgsConstructor(access = AccessLevel.PROTECTED) @Builder @AllArgsConstructor
public class FreeBoardComment {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "comment_id") private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "post_id", nullable = false) private FreeBoardPost post;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false) private Member member;
    @Column(nullable = false, columnDefinition = "TEXT") private String content;
    @Column(nullable = false) @Builder.Default private boolean isBlinded = false;
    @Column(nullable = false, updatable = false) @Builder.Default private LocalDateTime createdAt = LocalDateTime.now();
    @Column(nullable = false) @Builder.Default private LocalDateTime updatedAt = LocalDateTime.now();

    public void update(String content) { this.content = content; this.updatedAt = LocalDateTime.now(); }
    public void blind() { isBlinded = true; }
    public void restore() { isBlinded = false; }
}
