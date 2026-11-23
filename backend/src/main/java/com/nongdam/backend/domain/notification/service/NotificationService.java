package com.nongdam.backend.domain.notification.service;

import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.notification.dto.NotificationPageResponse;
import com.nongdam.backend.domain.notification.dto.NotificationResponse;
import com.nongdam.backend.domain.notification.entity.Notification;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import com.nongdam.backend.domain.notification.repository.NotificationRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;
import java.util.Set;

/**
 * 알림 보관함.
 *
 * <p>바깥에서 쓰는 입구는 두 갈래입니다.
 * <ul>
 *   <li><b>조회·정리</b> — 컨트롤러가 부르는 {@code list / markRead / markAllRead / delete}</li>
 *   <li><b>적재</b> — 다른 도메인 서비스가 부르는 {@link #notify} / {@link #notifyIfNotSelf}</li>
 * </ul>
 *
 * <p>적재 쪽은 <b>호출한 트랜잭션에 그대로 얹힙니다.</b> 댓글이 저장됐는데 알림만
 * 사라지거나 그 반대가 되는 상태를 만들지 않기 위해서입니다. 대신 알림 하나
 * 때문에 본 기능이 실패하면 안 되므로, 받는 사람이 없거나 탈퇴한 경우처럼
 * 정상적인 '보낼 곳 없음'은 조용히 건너뜁니다.
 */
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class NotificationService {

    private static final int DEFAULT_PAGE_SIZE = 20;
    private static final int MAX_PAGE_SIZE = 50;

    private static final int TARGET_MAX_LENGTH = 200;
    private static final int MESSAGE_MAX_LENGTH = 300;

    private final NotificationRepository notificationRepository;
    private final NotificationSettingsService settingsService;
    private final MemberRepository memberRepository;

    /* ────────────────────────── 조회 · 정리 ────────────────────────── */

    public NotificationPageResponse list(int page, int size, Authentication authentication) {
        Long memberId = currentMemberId(authentication);
        Set<NotificationKind> kinds = settingsService.enabledKinds(memberId);

        int safePage = Math.max(1, page);
        int safeSize = Math.max(1, Math.min(size <= 0 ? DEFAULT_PAGE_SIZE : size, MAX_PAGE_SIZE));

        // 모든 종류를 꺼두면 IN () 이 되어 DB 마다 동작이 갈린다. 빈 목록으로 끊는다.
        if (kinds.isEmpty()) {
            return NotificationPageResponse.builder()
                    .items(List.of()).page(safePage).size(safeSize)
                    .totalElements(0).totalPages(0).unreadCount(0)
                    .build();
        }

        Page<Notification> result = notificationRepository
                .findAllByMemberIdAndKindInOrderByCreatedAtDesc(
                        memberId, kinds, PageRequest.of(safePage - 1, safeSize));

        return NotificationPageResponse.builder()
                .items(result.getContent().stream().map(NotificationResponse::from).toList())
                .page(safePage)
                .size(safeSize)
                .totalElements(result.getTotalElements())
                .totalPages(result.getTotalPages())
                .unreadCount(notificationRepository
                        .countByMemberIdAndKindInAndIsReadFalse(memberId, kinds))
                .build();
    }

    @Transactional
    public NotificationResponse markRead(Long notificationId, Authentication authentication) {
        Notification notification = findMine(notificationId, currentMemberId(authentication));
        notification.markRead();
        return NotificationResponse.from(notification);
    }

    /** @return 이번 호출로 읽음 처리된 개수 */
    @Transactional
    public int markAllRead(Authentication authentication) {
        Long memberId = currentMemberId(authentication);
        Set<NotificationKind> kinds = settingsService.enabledKinds(memberId);
        return kinds.isEmpty() ? 0 : notificationRepository.markAllRead(memberId, kinds);
    }

    @Transactional
    public void delete(Long notificationId, Authentication authentication) {
        notificationRepository.delete(findMine(notificationId, currentMemberId(authentication)));
    }

    /** @return 이번 호출로 삭제된 개수 */
    @Transactional
    public int deleteAll(Authentication authentication) {
        Long memberId = currentMemberId(authentication);
        Set<NotificationKind> kinds = settingsService.enabledKinds(memberId);
        return kinds.isEmpty() ? 0 : notificationRepository.deleteAllVisible(memberId, kinds);
    }

    /* ────────────────────────── 적재 (트리거용) ────────────────────────── */

    /**
     * 알림 한 건을 쌓습니다. 다른 도메인 서비스가 자기 트랜잭션 안에서 호출합니다.
     *
     * @param recipient 받는 사람. null 이거나 탈퇴한 회원이면 아무 일도 하지 않습니다.
     * @param target    화면에서 강조되는 조각 — 품목명, 글 제목
     * @param message   그 뒤에 붙는 문장 — "가격이 8.4% 올랐어요"
     * @param linkUrl   눌렀을 때 이동할 프론트 경로
     */
    @Transactional
    public void notify(Member recipient, NotificationKind kind,
                       String target, String message, String linkUrl) {
        if (recipient == null || recipient.isDeleted()) {
            return;
        }
        notificationRepository.save(Notification.builder()
                .member(recipient)
                .kind(kind)
                .target(truncate(target, TARGET_MAX_LENGTH))
                .message(truncate(message, MESSAGE_MAX_LENGTH))
                .linkUrl(linkUrl)
                .build());
    }

    /**
     * 내가 한 행동으로 나에게 알림이 가지 않게 거릅니다 — 내 글에 내가 댓글을
     * 달거나 좋아요를 누르는 경우가 실제로 흔합니다.
     *
     * @param actorId 행동한 사람의 회원 id
     */
    @Transactional
    public void notifyIfNotSelf(Member recipient, Long actorId, NotificationKind kind,
                                String target, String message, String linkUrl) {
        if (recipient == null || recipient.getId().equals(actorId)) {
            return;
        }
        notify(recipient, kind, target, message, linkUrl);
    }

    /* ────────────────────────── 내부 ────────────────────────── */

    private Notification findMine(Long notificationId, Long memberId) {
        return notificationRepository.findByIdAndMemberId(notificationId, memberId)
                .orElseThrow(() -> new ResponseStatusException(
                        HttpStatus.NOT_FOUND, "알림을 찾을 수 없습니다."));
    }

    /**
     * 알림은 전부 로그인 사용자 전용입니다. 게시판과 달리 비로그인 열람이 없으므로
     * 인증이 없으면 바로 401 로 끊습니다.
     */
    private Long currentMemberId(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        if (!memberRepository.existsById(memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "회원 정보를 찾을 수 없습니다.");
        }
        return memberId;
    }

    private String truncate(String value, int maxLength) {
        String safe = value == null ? "" : value.trim();
        return safe.length() <= maxLength ? safe : safe.substring(0, maxLength - 1) + "…";
    }
}
