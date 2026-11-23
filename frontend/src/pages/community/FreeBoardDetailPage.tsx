import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { ArrowLeft, EyeSlash, Flag, Heart, WarningCircle } from '@phosphor-icons/react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import type { FreeBoardComment, FreeBoardPost } from '../../types';
import {
  createFreeBoardComment,
  deleteFreeBoardComment,
  deleteFreeBoardPost,
  fetchFreeBoardComments,
  fetchFreeBoardPostDetail,
  likeFreeBoardPost,
  unlikeFreeBoardPost,
  updateFreeBoardComment,
} from '../../api/freeBoard';
import { isApiError } from '../../api/client';
import { formatBoardDateTime, isMyContent } from '../../lib/board';
import { BLINDED_COMMENT_NOTICE, previewText } from '../../lib/report';
import ReportModal from '../../components/community/ReportModal';
import type { ReportTargetType } from '../../types';
import { usePostLikeToast } from '../../lib/usePostLikeToast';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { cn } from '../../lib/cn';
import {
  COMMENT_LENGTH_HINT,
  COMMENT_LENGTH_MESSAGE,
  COMMENT_MAX_LENGTH,
  COMMENTS_PER_PAGE,
  isCommentLengthValid,
  sliceCommentPage,
  sortCommentsByOldest,
  totalCommentPages,
} from '../../lib/comment';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Chip } from '../../components/ui/Chip';
import LikeButton from '../../components/common/LikeButton';
import { CommentCounter, CommentPagination } from '../../components/common/CommentControls';
import { FieldError } from '../../components/ui/Field';
import { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 자유게시판 상세 — MVP: 목업 데이터(data/mockFreeBoard.ts)로 전문을 보여준다.
 * 게시글 수정/삭제는 목록이 아니라 이 화면(본문 카드의 구분선 아래 오른쪽)에서 제공한다.
 */
export default function FreeBoardDetailPage() {
  const { postId } = useParams<{ postId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showToast } = useToast();
  const showPostLikeToast = usePostLikeToast();

  const [post, setPost] = useState<FreeBoardPost | null>(null);
  const [error, setError] = useState('');
  /**
   * 블라인드 처리돼 볼 수 없는 글. 서버가 403 + 안내 문구로 알려주므로
   * 일반 오류(404 등)와 화면을 갈라 "왜 안 보이는지"를 설명한다.
   * 관리자·작성자에게는 애초에 403 이 오지 않아 본문이 그대로 보인다.
   */
  const [blindedMessage, setBlindedMessage] = useState('');

  /** 열려 있는 신고 모달의 대상 — 글이면 targetType 'POST', 댓글이면 'COMMENT' */
  const [reportTarget, setReportTarget] = useState<{
    type: ReportTargetType;
    id: string;
    label: string;
  } | null>(null);
  const [reportNotice, setReportNotice] = useState('');

  const [comments, setComments] = useState<FreeBoardComment[]>([]);
  const [commentPage, setCommentPage] = useState(1);
  const [commentContent, setCommentContent] = useState('');
  const [commentError, setCommentError] = useState('');
  const [commentSubmitting, setCommentSubmitting] = useState(false);

  const [editingCommentId, setEditingCommentId] = useState<string | null>(null);
  const [editingContent, setEditingContent] = useState('');
  const [editingError, setEditingError] = useState('');

  useEffect(() => {
    if (!postId) return;
    fetchFreeBoardPostDetail(postId)
      .then(setPost)
      .catch((err: unknown) => {
        if (isApiError(err, 403)) {
          setBlindedMessage(err.message);
          return;
        }
        setError(err instanceof Error ? err.message : '조회에 실패했습니다.');
      });
    // 블라인드 글이면 댓글도 403 이라 목록은 비워둔 채 안내 화면으로 간다
    fetchFreeBoardComments(postId)
      .then(setComments)
      .catch(() => setComments([]));
    setCommentPage(1);
  }, [postId]);

  // 목업/BE 응답 순서에 의존하지 않도록 화면에서 오래된 순으로 정렬한다
  const sortedComments = useMemo(() => sortCommentsByOldest(comments), [comments]);
  const totalPages = totalCommentPages(sortedComments.length);
  // 댓글이 지워져 페이지 수가 줄면 보고 있던 페이지를 마지막 페이지로 당긴다
  const page = Math.min(commentPage, totalPages);
  const pageComments = sliceCommentPage(sortedComments, page);

  useEffect(() => {
    setCommentPage((prev) => Math.min(prev, totalPages));
  }, [totalPages]);

  const isMyPost = Boolean(post) && isMyContent(user, post?.authorNickname ?? '', post?.authorId);
  const isAdmin = user?.role === 'ADMIN';
  /**
   * 수정은 작성자 본인만, 삭제는 본인 또는 관리자.
   * 서버(FreeBoardService.checkOwner)는 관리자에게 수정까지 허용하지만, 남의 글 본문을 운영진이
   * 고치는 건 게시판 관례상 막는다 — 관리자는 테스트 글 · 문제 글을 지우는 용도로만 쓴다.
   * 댓글도 아래에서 같은 규칙(canManage = 본인, canDelete = 본인 또는 관리자)을 쓴다.
   */
  const canEditPost = isMyPost;
  const canDeletePost = isMyPost || (Boolean(post) && isAdmin);
  /** 신고는 로그인한 사용자가 '남의 글'에만 할 수 있다 — 내 글은 버튼 자체를 내린다 */
  const canReportPost = Boolean(user && post) && !isMyPost;

  /**
   * 신고 접수 완료. 임계값에 걸려 대상이 가려졌다면 화면을 곧바로 그 상태로 바꾼다 —
   * 글이면 블라인드 안내로 넘어가고, 댓글이면 목록을 다시 읽어 사라진 것을 반영한다.
   */
  const handleReported = (blinded: boolean, message: string) => {
    const target = reportTarget;
    setReportTarget(null);
    setReportNotice(message);
    if (!blinded || !target) return;
    if (target.type === 'POST') {
      setBlindedMessage('신고가 접수되어 블라인드 처리된 게시글입니다.');
      return;
    }
    if (postId) {
      void fetchFreeBoardComments(postId)
        .then(setComments)
        .catch(() => undefined);
    }
  };

  // 좋아요 여부는 회원별 상태라 서버 응답(post.liked)을 그대로 따른다 — 로컬 state 로
  // 들고 있으면 다시 들어왔을 때 초기화돼 이미 누른 글이 빈 하트로 보인다.
  const handleToggleLike = async () => {
    if (!post) return;
    if (!user) {
      showToast({
        icon: <Heart size={26} weight="bold" className="text-up-ink" />,
        message: '좋아요를 하려면 로그인이 필요합니다.',
        actionLabel: '로그인 페이지로 이동하기',
        actionTo: '/login',
      });
      return;
    }
    const next = !post.liked;
    try {
      const updated = await (next ? likeFreeBoardPost(post.id) : unlikeFreeBoardPost(post.id));
      setPost(updated);
      // 서버 반영 성공 후 실제 응답 상태를 기준으로 안내한다.
      showPostLikeToast(post.title, updated.liked ?? next);
    } catch {
      // 요청이 실패한 경우 성공 토스트를 띄우지 않는다.
    }
  };

  const handleDeletePost = async () => {
    if (!post) return;
    if (!window.confirm('이 게시글을 삭제할까요? 삭제하면 되돌릴 수 없어요.')) return;
    await deleteFreeBoardPost(post.id);
    navigate('/community/free');
  };

  const handleCommentSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!post || commentSubmitting) return;
    if (!user) {
      setCommentError('로그인이 필요합니다. 로그인 후 댓글을 작성해주세요.');
      return;
    }
    const trimmed = commentContent.trim();
    if (!isCommentLengthValid(trimmed)) {
      setCommentError(COMMENT_LENGTH_MESSAGE);
      return;
    }

    setCommentSubmitting(true);
    try {
      const comment = await createFreeBoardComment({
        postId: post.id,
        authorNickname: user?.nickname ?? '익명',
        content: trimmed,
      });
      setComments((prev) => [...prev, comment]);
      // 오래된 순 정렬이라 새 댓글은 항상 마지막 페이지에 붙는다 — 그 페이지로 옮겨준다
      setCommentPage(Math.ceil((comments.length + 1) / COMMENTS_PER_PAGE));
      setCommentContent('');
      setCommentError('');
    } catch (err) {
      setCommentError(err instanceof Error ? err.message : '댓글 등록에 실패했습니다.');
    } finally {
      setCommentSubmitting(false);
    }
  };

  const startEditComment = (comment: FreeBoardComment) => {
    setEditingCommentId(comment.id);
    setEditingContent(comment.content);
    setEditingError('');
  };

  const cancelEditComment = () => {
    setEditingCommentId(null);
    setEditingContent('');
    setEditingError('');
  };

  const saveEditComment = async (commentId: string) => {
    const trimmed = editingContent.trim();
    if (!isCommentLengthValid(trimmed)) {
      setEditingError(COMMENT_LENGTH_MESSAGE);
      return;
    }
    const updated = await updateFreeBoardComment(commentId, trimmed);
    setComments((prev) => prev.map((c) => (c.id === commentId ? updated : c)));
    cancelEditComment();
  };

  const handleDeleteComment = async (commentId: string) => {
    if (!window.confirm('이 댓글을 삭제할까요?')) return;
    await deleteFreeBoardComment(commentId);
    setComments((prev) => prev.filter((c) => c.id !== commentId));
  };

  if (blindedMessage) {
    return (
      <>
        <PageHead
          title="볼 수 없는 게시글입니다"
          aside={
            <Button className="shrink-0" onClick={() => navigate('/community/free')}>
              <ArrowLeft size={16} weight="bold" />
              자유게시판 목록
            </Button>
          }
        />
        <Card>
          <div className="flex flex-col items-center gap-3 px-4 py-10 text-center">
            <EyeSlash size={40} weight="duotone" className="text-ink-decor" />
            <strong className="font-display text-[17px] font-bold text-ink">
              {blindedMessage}
            </strong>
            <p className="max-w-md text-[14px] leading-relaxed text-ink-2">
              관리자가 확인한 뒤 문제가 없으면 다시 공개됩니다. 글쓴이 본인과 관리자는 그대로
              열람할 수 있습니다.
            </p>
            <Link
              to="/community/free"
              className="mt-1 font-semibold text-brand hover:text-brand-hover"
            >
              자유게시판 목록으로 돌아가기 →
            </Link>
          </div>
        </Card>
      </>
    );
  }
  if (error) {
    return (
      <Placeholder title={error}>
        <Link to="/community/free" className="font-semibold text-brand">
          자유게시판 목록으로 돌아가기 →
        </Link>
      </Placeholder>
    );
  }
  if (!post) return null;

  return (
    <>
      <PageHead
        title={post.title}
        aside={
          <Button className="shrink-0" onClick={() => navigate('/community/free')}>
            <ArrowLeft size={16} weight="bold" />
            자유게시판 목록
          </Button>
        }
      />

      {reportNotice && (
        <div className="mb-4 rounded-xl border border-green-200 bg-brand-soft px-4 py-3 text-[13.5px] font-semibold text-stable-ink">
          {reportNotice}
        </div>
      )}

      <Card className="mb-11">
        {/* 작성자는 왼쪽, 작성일은 카드 오른쪽 끝 — 둘의 글자 크기를 맞춘다 */}
        <div className="mb-3 flex items-baseline gap-2 text-ink-2">
          {post.notice && <Chip tone="accent">공지</Chip>}
          <span className="text-[20.25px] font-bold text-ink">{post.authorNickname}</span>
          <span className="ml-auto shrink-0 text-[12px] text-ink-3">
            {formatBoardDateTime(post.updatedAt ?? post.createdAt)}
          </span>
        </div>
        <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-ink-2">
          {post.content}
        </p>

        {post.imageUrls && post.imageUrls.length > 0 && (
          <div className="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-3">
            {post.imageUrls.map((url, index) => (
              <a key={url} href={url} target="_blank" rel="noreferrer">
                <img
                  src={url}
                  alt={`첨부 이미지 ${index + 1}`}
                  className="aspect-square w-full rounded-lg border border-line object-cover"
                />
              </a>
            ))}
          </div>
        )}

        {/* 구분선 아래: 좋아요 + 안내 문구, 오른쪽 끝에 내 글이면 수정/삭제, 관리자면 삭제 */}
        <div className="mt-4 flex items-center gap-3 border-t border-line pt-3.5">
          <LikeButton liked={Boolean(post.liked)} count={post.likeCount} onToggle={handleToggleLike} size={22} />
          <p className="text-[13.5px] text-ink-3">
            이 게시글이 마음에 들었다면, 좋아요를 눌러 보세요!
          </p>

          {(canDeletePost || canReportPost) && (
            <div className="ml-auto flex shrink-0 items-center gap-1">
              {canReportPost && (
                <button
                  type="button"
                  onClick={() =>
                    setReportTarget({ type: 'POST', id: post.id, label: post.title })
                  }
                  className="flex cursor-pointer items-center gap-1 rounded-lg px-2.5 py-1 text-[13px] font-semibold text-ink-3 transition-colors hover:bg-up-soft hover:text-up-ink"
                >
                  <Flag size={13} weight="bold" />
                  신고
                </button>
              )}
              {canEditPost && (
                <button
                  type="button"
                  onClick={() => navigate(`/community/free/${post.id}/edit`)}
                  className="cursor-pointer rounded-lg px-2.5 py-1 text-[13px] font-semibold text-ink-3 transition-colors hover:bg-surface-2 hover:text-brand"
                >
                  수정
                </button>
              )}
              {canDeletePost && (
                <button
                  type="button"
                  onClick={handleDeletePost}
                  className="cursor-pointer rounded-lg px-2.5 py-1 text-[13px] font-semibold text-ink-3 transition-colors hover:bg-up-soft hover:text-up-ink"
                >
                  삭제
                </button>
              )}
            </div>
          )}
        </div>
      </Card>

      <section>
        <h2 className="mb-4 text-[15px] font-semibold text-ink-2">
          총 {comments.length}건의 댓글이 있습니다
        </h2>

        {/* 댓글 목록 · 페이지 넘김 · 입력창을 한 박스로 합친다.
            Card 컴포넌트는 p-[18px] 이 붙어 있어 영역별로 패딩을 따로 줄 수 없으므로
            같은 외형(rounded-xl / border-line / bg-surface / shadow-card)을 직접 쓴다. */}
        <div className="rounded-xl border border-line bg-surface shadow-card">
          {pageComments.length === 0 ? (
            <div className="px-[18px] py-10 text-center text-sm text-ink-3">
              <strong className="mb-1.5 block font-display text-[15px] font-bold text-brand">
                아직 댓글이 없습니다.
              </strong>
              첫 댓글을 남겨보세요.
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {pageComments.map((comment) => {
                const canManage = isMyContent(user, comment.authorNickname, comment.authorId);
                // 서버의 checkOwner 가 관리자를 통과시키므로 남의 댓글도 지울 수 있다.
                // 수정은 작성자 본인만 — 남의 말을 고쳐 쓰는 일은 만들지 않는다.
                const canDelete = canManage || isAdmin;
                const canReport = Boolean(user) && !canManage;
                const isEditing = editingCommentId === comment.id;
                // 원 게시글 작성자가 단 댓글임을 표시한다 (건의게시판의 '건의자' 배지와 같은 어법)
                const isPostAuthor = comment.postAuthor ?? comment.authorNickname === post.authorNickname;
                return (
                  <li key={comment.id} className="px-[18px] py-3.5 first:rounded-t-xl">
                    <div className="mb-1.5 flex items-center gap-2">
                      {isPostAuthor && <Chip tone="brand">글쓴이</Chip>}
                      {/* 관리자만 본문을 그대로 보므로, 가려진 댓글임을 따로 표시해준다 */}
                      {comment.blinded && isAdmin && <Chip tone="up">숨김</Chip>}
                      <span className="text-[13.5px] font-semibold">{comment.authorNickname}</span>
                      <span className="ml-auto shrink-0 text-[12px] text-ink-3">
                        {formatBoardDateTime(comment.createdAt)}
                      </span>
                    </div>

                    {isEditing ? (
                      <div className="flex flex-col gap-2">
                        <textarea
                          aria-label="댓글 수정"
                          aria-invalid={Boolean(editingError)}
                          rows={2}
                          maxLength={COMMENT_MAX_LENGTH}
                          value={editingContent}
                          onChange={(e) => setEditingContent(e.target.value)}
                          className={cn(
                            'w-full resize-none rounded-[10px] border bg-surface px-3.5 py-3 text-[14px] text-ink outline-none transition',
                            editingError
                              ? 'border-up focus:ring-3 focus:ring-up-soft'
                              : 'border-line-strong focus:border-brand focus:ring-3 focus:ring-brand-soft',
                          )}
                        />
                        <div className="flex items-center gap-2">
                          {editingError && <FieldError>{editingError}</FieldError>}
                          <span className="ml-auto">
                            <CommentCounter length={editingContent.length} />
                          </span>
                        </div>
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={cancelEditComment}
                            className="cursor-pointer rounded-lg px-2.5 py-1 text-[12.5px] font-semibold text-ink-3 hover:bg-surface-2"
                          >
                            취소
                          </button>
                          <button
                            type="button"
                            onClick={() => saveEditComment(comment.id)}
                            className="cursor-pointer rounded-lg px-2.5 py-1 text-[12.5px] font-semibold text-brand hover:bg-brand-soft"
                          >
                            저장
                          </button>
                        </div>
                      </div>
                    ) : comment.blinded && !isAdmin ? (
                      /* 신고로 가려진 댓글 — 본문 대신 안내를 그 자리에 놓아
                         "댓글이 사라졌다"가 아니라 "가려졌다"로 읽히게 한다.
                         관리자는 판단해야 하므로 아래 분기에서 본문을 그대로 본다. */
                      <p className="flex items-center gap-1.5 rounded-lg bg-surface-2 px-3 py-2 text-[13.5px] font-semibold text-up-ink">
                        <WarningCircle size={15} weight="fill" className="shrink-0" />
                        {BLINDED_COMMENT_NOTICE}
                      </p>
                    ) : (
                      <>
                        <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-ink-2">
                          {comment.content}
                        </p>
                        {(canManage || canDelete || canReport) && (
                          <div className="mt-2 flex justify-end gap-1">
                            {canReport && (
                              <button
                                type="button"
                                onClick={() =>
                                  setReportTarget({
                                    type: 'COMMENT',
                                    id: comment.id,
                                    label: previewText(comment.content),
                                  })
                                }
                                className="flex cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-[12px] font-semibold text-ink-3 hover:bg-up-soft hover:text-up-ink"
                              >
                                <Flag size={12} weight="bold" />
                                신고
                              </button>
                            )}
                            {canManage && (
                              <button
                                type="button"
                                onClick={() => startEditComment(comment)}
                                className="cursor-pointer rounded-lg px-2 py-1 text-[12px] font-semibold text-ink-3 hover:bg-surface-2 hover:text-brand"
                              >
                                수정
                              </button>
                            )}
                            {canDelete && (
                              <button
                                type="button"
                                onClick={() => handleDeleteComment(comment.id)}
                                className="cursor-pointer rounded-lg px-2 py-1 text-[12px] font-semibold text-ink-3 hover:bg-up-soft hover:text-up-ink"
                              >
                                삭제
                              </button>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          {/* 댓글이 10개를 넘어 2페이지째가 생길 때부터 나타난다 */}
          <CommentPagination page={page} totalPages={totalPages} onChange={setCommentPage} />

          {/* 구분선 아래 '박스 안의 박스' — 안내 문구는 placeholder 라 입력하면 사라진다 */}
          <div className="border-t border-line p-[18px]">
            <form
              onSubmit={handleCommentSubmit}
              noValidate
              className={cn(
                'rounded-xl border bg-surface-2 p-3.5 transition',
                commentError
                  ? 'border-up focus-within:ring-3 focus-within:ring-up-soft'
                  : 'border-line-strong focus-within:border-brand focus-within:ring-3 focus-within:ring-brand-soft',
              )}
            >
              <textarea
                aria-label="댓글 입력"
                aria-invalid={Boolean(commentError)}
                rows={3}
                maxLength={COMMENT_MAX_LENGTH}
                placeholder={`이 글에 댓글을 남겨보세요. ${COMMENT_LENGTH_HINT}`}
                value={commentContent}
                onChange={(e) => setCommentContent(e.target.value)}
                className="w-full resize-none bg-transparent text-[15px] leading-relaxed text-ink outline-none placeholder:text-ink-decor"
              />
              <div className="mt-2 flex items-center gap-3 border-t border-line pt-2.5">
                {commentError && <FieldError>{commentError}</FieldError>}
                <div className="ml-auto flex shrink-0 items-center gap-3">
                  <CommentCounter length={commentContent.length} />
                  <Button type="submit" size="sm" disabled={commentSubmitting}>
                    {commentSubmitting ? '등록 중...' : '댓글 등록'}
                  </Button>
                </div>
              </div>
            </form>
          </div>
        </div>
      </section>

      {reportTarget && (
        <ReportModal
          targetType={reportTarget.type}
          targetId={reportTarget.id}
          targetLabel={reportTarget.label}
          onClose={() => setReportTarget(null)}
          onSubmitted={handleReported}
        />
      )}
    </>
  );
}
