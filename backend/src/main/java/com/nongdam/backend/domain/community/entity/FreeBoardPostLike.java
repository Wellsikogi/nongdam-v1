package com.nongdam.backend.domain.community.entity;

import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*;
import lombok.*;

import java.time.LocalDateTime;

@Entity
@Table(name = "free_board_post_likes", uniqueConstraints = @UniqueConstraint(
        name = "uk_free_board_post_like", columnNames = {"post_id", "member_id"}))
@Getter @NoArgsConstructor(access = AccessLevel.PROTECTED) @Builder @AllArgsConstructor
public class FreeBoardPostLike {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "like_id") private Long id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "post_id", nullable = false) private FreeBoardPost post;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false) private Member member;
    @Column(nullable = false) @Builder.Default private LocalDateTime createdAt = LocalDateTime.now();
}
