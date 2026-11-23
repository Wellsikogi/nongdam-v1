package com.nongdam.backend.domain.notification.repository;

import com.nongdam.backend.domain.notification.entity.Notification;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.Collection;
import java.util.Optional;

/**
 * 모든 메서드가 memberId 를 조건으로 받습니다 — 알림은 예외 없이 "내 것"만
 * 보고 만지는 자원이라, 남의 알림에 닿을 수 있는 메서드를 아예 만들지 않는
 * 편이 안전합니다(id 만 받는 findById 를 서비스에서 쓰지 않는 이유).
 *
 * kind 필터가 붙는 것은 수신 설정 때문입니다. 꺼둔 종류는 적재는 하되
 * 조회에서 빼는 방식이라(D-5 = B), 목록·개수·읽음·삭제가 모두 같은 기준을
 * 따라야 화면이 어긋나지 않습니다.
 */
public interface NotificationRepository extends JpaRepository<Notification, Long> {

    Page<Notification> findAllByMemberIdAndKindInOrderByCreatedAtDesc(
            Long memberId, Collection<NotificationKind> kinds, Pageable pageable);

    long countByMemberIdAndKindInAndIsReadFalse(
            Long memberId, Collection<NotificationKind> kinds);

    Optional<Notification> findByIdAndMemberId(Long id, Long memberId);

    /**
     * 보이는 알림만 읽음 처리합니다. 벌크 UPDATE 라 영속성 컨텍스트를 거치지
     * 않으므로, 같은 트랜잭션에서 알림 엔티티를 다시 읽는 코드가 생기면
     * clearAutomatically 를 켜야 합니다(지금은 호출 직후 개수만 세므로 불필요).
     */
    @Modifying
    @Query("""
            update Notification n
               set n.isRead = true
             where n.member.id = :memberId
               and n.kind in :kinds
               and n.isRead = false
            """)
    int markAllRead(@Param("memberId") Long memberId,
                    @Param("kinds") Collection<NotificationKind> kinds);

    /**
     * '전체 삭제'도 보이는 것만 지웁니다. 꺼둔 종류의 알림까지 함께 사라지면,
     * 다시 켰을 때 지난 알림이 보인다는 화면 안내와 어긋납니다.
     */
    @Modifying
    @Query("""
            delete from Notification n
             where n.member.id = :memberId
               and n.kind in :kinds
            """)
    int deleteAllVisible(@Param("memberId") Long memberId,
                         @Param("kinds") Collection<NotificationKind> kinds);
}
