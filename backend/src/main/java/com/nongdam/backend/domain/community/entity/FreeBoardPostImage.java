package com.nongdam.backend.domain.community.entity;

import jakarta.persistence.*;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

@Entity
@Table(name = "free_board_post_images")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class FreeBoardPostImage {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "image_id")
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "post_id", nullable = false)
    private FreeBoardPost post;

    @Column(nullable = false, length = 500)
    private String url;

    @Column(name = "original_name", nullable = false, length = 255)
    private String originalName;

    @Column(name = "size_bytes", nullable = false)
    private long sizeBytes;

    @Column(name = "sort_order", nullable = false)
    private int sortOrder;

    @Column(nullable = false, updatable = false)
    private LocalDateTime createdAt = LocalDateTime.now();

    private FreeBoardPostImage(FreeBoardPost post, String url, String originalName,
                               long sizeBytes, int sortOrder) {
        this.post = post;
        this.url = url;
        this.originalName = originalName;
        this.sizeBytes = sizeBytes;
        this.sortOrder = sortOrder;
    }

    public static FreeBoardPostImage of(FreeBoardPost post, String url, String originalName,
                                        long sizeBytes, int sortOrder) {
        return new FreeBoardPostImage(post, url, originalName, sizeBytes, sortOrder);
    }
}
