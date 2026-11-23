package com.nongdam.backend.domain.community.service;

import com.nongdam.backend.domain.community.dto.*;
import com.nongdam.backend.domain.community.entity.*;
import com.nongdam.backend.domain.community.repository.*;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.entity.MemberRole;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.notification.entity.NotificationKind;
import com.nongdam.backend.domain.notification.service.NotificationService;
import com.nongdam.backend.global.exception.*;
import com.nongdam.backend.global.storage.FileStorageService;
import com.nongdam.backend.global.storage.FileStorageService.StoredImage;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.ArrayList;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class FreeBoardService {
    private static final int MAX_KEYWORD_LENGTH = 200;
    private final FreeBoardPostRepository postRepository;
    private final FreeBoardCommentRepository commentRepository;
    private final FreeBoardPostLikeRepository likeRepository;
    private final MemberRepository memberRepository;
    private final FileStorageService fileStorageService;
    private final NotificationService notificationService;

    private static final int MAX_IMAGE_COUNT = 3;

    /** 알림에서 글로 돌아올 때 쓰는 경로 — App.tsx 의 /community/free/:postId 라우트 */
    private static String postLink(Long postId) { return "/community/free/" + postId; }

    /**
     * 목록 조회. 검색과 페이징을 한 번에 처리한다 —
     * 페이징만 서버에서 하고 검색을 화면에서 걸러내면 "지금 페이지 안에서만" 검색되므로
     * 결과가 누락된다. 인기 게시글(sort=popular)은 상위 N개 고정이라 페이징 대상이 아니다.
     */
    public FreeBoardPostPageResponse getPosts(FreeBoardPostSearchRequest request,
                                              Authentication authentication) {
        // 공지 = 관리자가 쓴 글. 최신 · 인기 목록에서는 빠지고 sort=notice 로만 받는다(화면의 공지 섹션).
        if ("notice".equalsIgnoreCase(request.getSort())) {
            int limit = clamp(request.getLimit(), 50);
            List<FreeBoardPost> posts = postRepository.findNotices(MemberRole.ADMIN, PageRequest.of(0, limit));
            return toPageResponse(posts, authentication, 1, limit, posts.size(), 1);
        }
        if ("popular".equalsIgnoreCase(request.getSort())) {
            int limit = clamp(request.getLimit(), 50);
            List<FreeBoardPost> posts =
                    isAdmin(authentication)
                            ? postRepository.findAllExcludingRoleOrderByLikeCountDesc(MemberRole.ADMIN, PageRequest.of(0, limit))
                            : postRepository.findVisibleExcludingRoleOrderByLikeCountDesc(MemberRole.ADMIN, PageRequest.of(0, limit));
            return toPageResponse(posts, authentication, 1, limit, posts.size(), 1);
        }

        int page = Math.max(1, request.getPage());
        int size = clamp(request.getSize(), 50);
        Pageable pageable = PageRequest.of(page - 1, size);
        String keyword = request.getQ() == null ? "" : request.getQ().trim();
        if (keyword.length() > MAX_KEYWORD_LENGTH) {
            throw new IllegalArgumentException("검색어는 200자 이하로 입력해주세요.");
        }

        Page<FreeBoardPost> result = keyword.isEmpty()
                ? (isAdmin(authentication)
                    ? postRepository.findAllExcludingRoleOrderByUpdatedAtDesc(MemberRole.ADMIN, pageable)
                    : postRepository.findVisibleExcludingRoleOrderByUpdatedAtDesc(MemberRole.ADMIN, pageable))
                : (isAdmin(authentication)
                    ? postRepository.search(
                            FreeBoardSearchField.from(request.getField()).name(),
                            "%" + keyword.toLowerCase() + "%",
                            keyword.toLowerCase(),
                            pageable)
                    : postRepository.searchVisible(
                            FreeBoardSearchField.from(request.getField()).name(),
                            "%" + keyword.toLowerCase() + "%",
                            keyword.toLowerCase(),
                            pageable));

        return toPageResponse(result.getContent(), authentication, page, size,
                result.getTotalElements(), result.getTotalPages());
    }

    private int clamp(int value, int max) { return Math.max(1, Math.min(value, max)); }

    private FreeBoardPostPageResponse toPageResponse(List<FreeBoardPost> posts,
                                                     Authentication authentication,
                                                     int page, int size,
                                                     long totalElements, int totalPages) {
        Set<Long> likedPostIds = likedPostIds(posts, authentication);
        Map<Long, Long> commentCounts = commentCounts(posts);
        return FreeBoardPostPageResponse.builder()
                .items(posts.stream()
                        .map(post -> FreeBoardPostResponse.from(post,
                                likedPostIds.contains(post.getId()),
                                commentCounts.getOrDefault(post.getId(), 0L)))
                        .toList())
                .page(page).size(size)
                .totalElements(totalElements).totalPages(totalPages)
                .build();
    }

    /**
     * 좋아요한 글 목록 — 로그인 사용자 전용이라 인증이 없으면 401 을 던진다
     * (목록/상세와 달리 "누구의 좋아요인지" 없이는 의미가 없다).
     */
    public FreeBoardPostPageResponse getLikedPosts(int page, int size, Authentication authentication) {
        Member member = currentMember(authentication);
        int safePage = Math.max(1, page);
        int safeSize = clamp(size, 50);
        Page<FreeBoardPost> result = likeRepository.findVisibleLikedPostsByMemberId(
                member.getId(), PageRequest.of(safePage - 1, safeSize));
        return toPageResponse(result.getContent(), authentication, safePage, safeSize,
                result.getTotalElements(), result.getTotalPages());
    }

    /** 목록 한 페이지의 댓글 수 — 글 id → 건수. 댓글이 없는 글은 맵에 없다. */
    private Map<Long, Long> commentCounts(List<FreeBoardPost> posts) {
        if (posts.isEmpty()) return Map.of();
        List<Long> ids = posts.stream().map(FreeBoardPost::getId).toList();
        Map<Long, Long> counts = new HashMap<>();
        for (Object[] row : commentRepository.countByPostIds(ids)) {
            counts.put((Long) row[0], (Long) row[1]);
        }
        return counts;
    }

    /**
     * 상세 조회 — 열 때마다 조회수를 1 올린다 (V26, 레시피와 같은 규칙).
     * 클래스가 readOnly 트랜잭션이라 쓰기 트랜잭션을 따로 건다. 조회수는 참고용 수치라
     * 로그인 여부 · 본인 글 여부 · 새로고침을 가리지 않는다.
     */
    @Transactional
    public FreeBoardPostResponse getPost(Long postId, Authentication authentication) {
        Long memberId = currentMemberIdOrNull(authentication);
        FreeBoardPost post = findPost(postId);
        ensurePostReadable(post, authentication);
        post.increaseViewCount();
        boolean liked = memberId != null && likeRepository.existsByPostIdAndMemberId(postId, memberId);
        return FreeBoardPostResponse.from(post, liked, commentRepository.countByPostId(postId));
    }

    @Transactional
    public FreeBoardPostResponse createPost(FreeBoardPostRequest request, Authentication authentication) {
        return createPost(request, List.of(), authentication);
    }

    @Transactional
    public FreeBoardPostResponse createPost(FreeBoardPostRequest request, List<MultipartFile> imageFiles,
                                            Authentication authentication) {
        FreeBoardPost post = FreeBoardPost.builder().title(request.getTitle()).content(request.getContent())
                .member(currentMember(authentication)).build();
        List<StoredImage> storedImages = storeImages(imageFiles);
        try {
            post.replaceImages(toEntities(post, storedImages));
            return FreeBoardPostResponse.from(postRepository.save(post));
        } catch (RuntimeException e) {
            storedImages.forEach(image -> fileStorageService.delete(image.url()));
            throw e;
        }
    }

    @Transactional
    public FreeBoardPostResponse updatePost(Long postId, FreeBoardPostRequest request, Authentication authentication) {
        return updatePost(postId, request, null, authentication);
    }

    @Transactional
    public FreeBoardPostResponse updatePost(Long postId, FreeBoardPostRequest request,
                                            List<MultipartFile> imageFiles, Authentication authentication) {
        FreeBoardPost post = findPost(postId);
        checkOwner(post.getMember(), authentication);
        List<StoredImage> storedImages = imageFiles == null ? null : storeImages(imageFiles);
        post.update(request.getTitle(), request.getContent());
        if (storedImages != null) {
            List<String> oldUrls = post.getImages().stream().map(FreeBoardPostImage::getUrl).toList();
            post.replaceImages(toEntities(post, storedImages));
            oldUrls.forEach(fileStorageService::delete);
        }
        return FreeBoardPostResponse.from(post);
    }

    @Transactional
    public void deletePost(Long postId, Authentication authentication) {
        FreeBoardPost post = findPost(postId);
        checkOwner(post.getMember(), authentication);
        post.getImages().stream().map(FreeBoardPostImage::getUrl).forEach(fileStorageService::delete);
        postRepository.delete(post);
    }

    @Transactional
    public FreeBoardPostResponse likePost(Long postId, Authentication authentication) {
        FreeBoardPost post = findPost(postId);
        Member member = currentMember(authentication);
        if (likeRepository.existsByPostIdAndMemberId(postId, member.getId())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "이미 좋아요를 눌렀습니다.");
        }
        likeRepository.save(FreeBoardPostLike.builder().post(post).member(member).build());
        post.increaseLikeCount();
        // 좋아요를 취소해도 알림은 남긴다 — "누가 좋아했다가 취소했다"까지 추적할 이유가 없고,
        // 이미 읽은 알림을 나중에 지우면 사용자 입장에서 더 이상하다.
        notificationService.notifyIfNotSelf(post.getMember(), member.getId(),
                NotificationKind.BOARD_LIKE, post.getTitle(),
                "글이 좋아요를 받았어요", postLink(post.getId()));
        return FreeBoardPostResponse.from(post, true);
    }

    @Transactional
    public FreeBoardPostResponse unlikePost(Long postId, Authentication authentication) {
        FreeBoardPost post = findPost(postId);
        Member member = currentMember(authentication);
        if (!likeRepository.existsByPostIdAndMemberId(postId, member.getId())) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "좋아요를 누르지 않은 게시글입니다.");
        }
        likeRepository.deleteByPostIdAndMemberId(postId, member.getId());
        post.decreaseLikeCount();
        return FreeBoardPostResponse.from(post, false);
    }

    public List<FreeBoardCommentResponse> getComments(Long postId, Authentication authentication) {
        FreeBoardPost post = findPost(postId);
        ensurePostReadable(post, authentication);
        // 블라인드 댓글도 목록에 남긴다 — 빼버리면 사용자에게는 삭제된 것처럼 보인다.
        // 화면이 그 자리에 "숨김 처리된 댓글" 안내를 놓을 수 있도록 자리를 지켜준다.
        //
        // 원문까지 볼 수 있는 것은 신고를 판단해야 하는 관리자뿐이다. 게시글 작성자도
        // 예외로 두지 않는다 — 남이 쓴 댓글이고, 자기 글에 달렸다는 이유로 가려진 내용을
        // 열람할 근거가 없다. 본문 마스킹은 DTO 가 처리한다.
        boolean canSeeBlindedContent = isAdmin(authentication);
        return commentRepository.findAllByPostIdOrderByCreatedAtAsc(postId).stream()
                .map(comment -> FreeBoardCommentResponse.from(comment, canSeeBlindedContent))
                .toList();
    }

    @Transactional
    public FreeBoardCommentResponse createComment(Long postId, FreeBoardCommentRequest request,
                                                   Authentication authentication) {
        String content = normalizeCommentContent(request.getContent());
        FreeBoardPost post = findPost(postId);
        ensurePostReadable(post, authentication);
        Member writer = currentMember(authentication);
        FreeBoardComment comment = FreeBoardComment.builder().post(post)
                .member(writer).content(content).build();
        FreeBoardCommentResponse response = FreeBoardCommentResponse.from(commentRepository.save(comment));
        notificationService.notifyIfNotSelf(post.getMember(), writer.getId(),
                NotificationKind.BOARD_COMMENT, post.getTitle(),
                "글에 새 댓글이 달렸어요", postLink(post.getId()));
        return response;
    }

    @Transactional
    public FreeBoardCommentResponse updateComment(Long commentId, FreeBoardCommentRequest request,
                                                   Authentication authentication) {
        FreeBoardComment comment = findComment(commentId);
        checkOwner(comment.getMember(), authentication);
        comment.update(normalizeCommentContent(request.getContent()));
        return FreeBoardCommentResponse.from(comment);
    }

    @Transactional
    public void deleteComment(Long commentId, Authentication authentication) {
        FreeBoardComment comment = findComment(commentId);
        checkOwner(comment.getMember(), authentication);
        commentRepository.delete(comment);
    }

    private FreeBoardPost findPost(Long postId) {
        return postRepository.findById(postId).orElseThrow(() -> new FreeBoardPostNotFoundException(postId));
    }
    private FreeBoardComment findComment(Long commentId) {
        return commentRepository.findById(commentId)
                .orElseThrow(() -> new FreeBoardCommentNotFoundException(commentId));
    }
    /**
     * 목록에 실린 글 중 내가 좋아요한 글의 id — 비로그인이거나 목록이 비면 빈 집합.
     */
    private Set<Long> likedPostIds(List<FreeBoardPost> posts, Authentication authentication) {
        Long memberId = currentMemberIdOrNull(authentication);
        if (memberId == null || posts.isEmpty()) return Set.of();
        List<Long> postIds = posts.stream().map(FreeBoardPost::getId).toList();
        return Set.copyOf(likeRepository.findLikedPostIds(memberId, postIds));
    }

    /** 목록/상세는 비로그인도 볼 수 있어서, 인증이 없으면 예외 대신 null 을 준다 */
    private Long currentMemberIdOrNull(Authentication authentication) {
        return authentication != null && authentication.getPrincipal() instanceof Long memberId
                ? memberId : null;
    }

    private Member currentMember(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        return memberRepository.findById(memberId).orElseThrow(() -> new MemberNotFoundException(memberId));
    }
    private void checkOwner(Member owner, Authentication authentication) {
        Member current = currentMember(authentication);
        if (!owner.getId().equals(current.getId()) && current.getRole() != MemberRole.ADMIN) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "작성자 또는 관리자만 수정하거나 삭제할 수 있습니다.");
        }
    }

    private void ensurePostReadable(FreeBoardPost post, Authentication authentication) {
        if (!post.isBlinded()) return;
        Long memberId = currentMemberIdOrNull(authentication);
        boolean owner = memberId != null && post.getMember().getId().equals(memberId);
        if (!owner && !isAdmin(authentication)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN,
                    "신고가 접수되어 블라인드 처리된 게시글입니다.");
        }
    }

    private boolean isAdmin(Authentication authentication) {
        return authentication != null && authentication.getAuthorities().stream()
                .anyMatch(authority -> "ROLE_ADMIN".equals(authority.getAuthority()));
    }

    private String normalizeCommentContent(String content) {
        String normalized = content == null ? "" : content.trim();
        if (normalized.length() < 5 || normalized.length() > 300) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "댓글은 5자 이상 300자 이하로 입력해주세요.");
        }
        return normalized;
    }

    private List<StoredImage> storeImages(List<MultipartFile> imageFiles) {
        List<MultipartFile> files = imageFiles == null ? List.of() : imageFiles.stream()
                .filter(file -> file != null && !file.isEmpty()).toList();
        if (files.size() > MAX_IMAGE_COUNT) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST,
                    "한 게시글에 최대 " + MAX_IMAGE_COUNT + "개까지 첨부할 수 있습니다.");
        }

        List<StoredImage> stored = new ArrayList<>();
        try {
            for (MultipartFile file : files) stored.add(fileStorageService.store(file));
            return stored;
        } catch (RuntimeException e) {
            stored.forEach(image -> fileStorageService.delete(image.url()));
            throw e;
        }
    }

    private List<FreeBoardPostImage> toEntities(FreeBoardPost post, List<StoredImage> storedImages) {
        return java.util.stream.IntStream.range(0, storedImages.size())
                .mapToObj(index -> {
                    StoredImage image = storedImages.get(index);
                    return FreeBoardPostImage.of(post, image.url(), image.originalName(), image.sizeBytes(), index);
                }).toList();
    }
}
