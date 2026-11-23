package com.nongdam.backend.domain.notification.entity;

import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*;
import lombok.*;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.OnDelete;
import org.hibernate.annotations.OnDeleteAction;

import java.time.LocalDateTime;

/**
 * 알림 한 건. 받는 사람(member) 기준으로 쌓입니다.
 *
 * target 과 message 가 나뉘어 있는 이유는 화면이 target 만 강조해서 그리기
 * 때문입니다 — "<b>배추</b> 가격이 8.4% 올랐어요". 서버가 문장을 통째로 만들어
 * 내려주면 프론트가 다시 쪼개야 합니다.
 */
@Entity
@Table(name = "notifications")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class Notification {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    @Column(name = "notification_id")
    private Long id;

    /**
     * 회원이 사라지면 알림도 함께 사라집니다.
     *
     * V9 의 FK 가 ON DELETE CASCADE 인데, 테스트는 Flyway 대신 Hibernate
     * create-drop 으로 스키마를 만듭니다. @OnDelete 를 붙이지 않으면 테스트
     * 스키마의 FK 에만 CASCADE 가 빠져, 운영에서는 되는 회원 삭제가
     * 테스트에서만 제약 위반으로 실패합니다.
     */
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "member_id", nullable = false)
    @OnDelete(action = OnDeleteAction.CASCADE)
    private Member member;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 30)
    private NotificationKind kind;

    /** 알림을 유발한 대상 — 품목명, 글 제목 등. 화면에서 강조되는 조각 */
    @Column(nullable = false, length = 200)
    private String target;

    @Column(nullable = false, length = 300)
    private String message;

    /** 눌렀을 때 이동할 프론트 경로 — "/community/free/12" */
    @Column(nullable = false, length = 500)
    private String linkUrl;

    @Column(nullable = false)
    @Builder.Default
    private boolean isRead = false;

    @CreationTimestamp
    @Column(nullable = false, updatable = false)
    private LocalDateTime createdAt;

    /** 이미 읽은 알림에 다시 호출해도 안전합니다(멱등). */
    public void markRead() {
        this.isRead = true;
    }
}
