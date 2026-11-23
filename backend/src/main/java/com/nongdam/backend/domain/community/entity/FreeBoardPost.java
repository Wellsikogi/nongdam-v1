package com.nongdam.backend.domain.community.entity;

import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*;
import lombok.*;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

@Entity
@Table(name = "free_board_posts")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@Builder
@AllArgsConstructor
public class FreeBoardPost {
    @Id @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "post_id") private Long id;
    @Column(nullable = false, length = 200) private String title;
    @Column(nullable = false, columnDefinition = "TEXT") private String content;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false) private Member member;
    @Column(nullable = false) @Builder.Default private int likeCount = 0;
    /** 조회수 — 상세를 열 때마다 +1 (V26). 레시피와 같은 규칙이며 중복 열람을 가리지 않는다 */
    @Column(nullable = false) @Builder.Default private int viewCount = 0;
    @Column(nullable = false) @Builder.Default private boolean isBlinded = false;
    @Column(nullable = false, updatable = false) @Builder.Default private LocalDateTime createdAt = LocalDateTime.now();
    @Column(nullable = false) @Builder.Default private LocalDateTime updatedAt = LocalDateTime.now();
    @OneToMany(mappedBy = "post", cascade = CascadeType.ALL, orphanRemoval = true)
    @Builder.Default private List<FreeBoardComment> comments = new ArrayList<>();
    @OneToMany(mappedBy = "post", cascade = CascadeType.ALL, orphanRemoval = true)
    @OrderBy("sortOrder ASC, id ASC")
    @Builder.Default private List<FreeBoardPostImage> images = new ArrayList<>();

    public void update(String title, String content) {
        this.title = title; this.content = content;
        this.updatedAt = LocalDateTime.now();
    }

    public void replaceImages(List<FreeBoardPostImage> newImages) {
        this.images.clear();
        if (newImages != null) {
            newImages.forEach(image -> {
                images.add(image);
            });
        }
    }
    public void increaseLikeCount() { likeCount++; }
    public void increaseViewCount() { viewCount++; }
    public void decreaseLikeCount() { likeCount = Math.max(0, likeCount - 1); }
    public void blind() { isBlinded = true; }
    public void restore() { isBlinded = false; }
}
