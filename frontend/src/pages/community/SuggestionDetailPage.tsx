import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft } from '@phosphor-icons/react';
import type { SuggestionComment, SuggestionPost } from '../../types';
import {
  createSuggestionComment,
  deleteSuggestion,
  deleteSuggestionComment,
  fetchSuggestionComments,
  fetchSuggestionDetail,
  updateSuggestionComment,
} from '../../api/suggestions';
import {
  SUGGESTION_CATEGORY_META,
  SUGGESTION_COMMENT_AUTHOR_META,
  SUGGESTION_STATUS_TONE,
} from '../../lib/suggestion';
import { formatBoardDateTime, isMyContent } from '../../lib/board';
import { useAuth } from '../../context/AuthContext';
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
import { CommentCounter, CommentPagination } from '../../components/common/CommentControls';
import { FieldError } from '../../components/ui/Field';
import { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 건의게시판 상세 — 백엔드 건의게시판 API에서 전문과 댓글을 조회한다.
 * 댓글 영역(합친 박스 · 오래된 순 10개 페이지네이션 · 길이 제한)은 자유게시판과
 * 같은 규칙을 쓴다 — 공통 부분은 lib/comment.ts, components/common/CommentControls.
 * 비밀글 접근 제어는 백엔드에서 작성자 본인 또는 관리자만 허용한다.
 */
export default function SuggestionDetailPage() {
  const { suggestionId } = useParams<{ suggestionId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();
  const [post, setPost] = useState<SuggestionPost | null>(null);
  const [error, setError] = useState('');

  const [comments, setComments] = useState<SuggestionComment[]>([]);
  const [commentPage, setCommentPage] = useState(1);
  const [commentContent, setCommentContent] = useState('');
  const [commentError, setCommentError] = useState('');
  const [commentSubmitting, setCommentSubmitting] = useState(false);
  const [editingCommentId, setEditingCommentId] = useState<string | null>(null);
  const [editingContent, setEditingContent] = useState('');
  const [editingError, setEditingError] = useState('');

  useEffect(() => {
    if (!suggestionId) return;
    fetchSuggestionDetail(suggestionId)
      .then(setPost)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : '조회에 실패했습니다.'),
      );
    fetchSuggestionComments(suggestionId)
      .then(setComments)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : '댓글 조회에 실패했습니다.'),
      );
    setCommentPage(1);
  }, [suggestionId]);

  // 목업/BE 응답 순서에 의존하지 않도록 화면에서 오래된 순으로 정렬한다
  const sortedComments = useMemo(() => sortCommentsByOldest(comments), [comments]);
  const totalPages = totalCommentPages(sortedComments.length);
  // 댓글이 지워져 페이지 수가 줄면 보고 있던 페이지를 마지막 페이지로 당긴다
  const page = Math.min(commentPage, totalPages);
  const pageComments = sliceCommentPage(sortedComments, page);

  useEffect(() => {
    setCommentPage((prev) => Math.min(prev, totalPages));
  }, [totalPages]);

  const handleCommentSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!post || commentSubmitting) return;
    const trimmed = commentContent.trim();
    if (!isCommentLengthValid(trimmed)) {
      setCommentError(COMMENT_LENGTH_MESSAGE);
      return;
    }

    setCommentSubmitting(true);
    try {
      const comment = await createSuggestionComment({
        postId: post.id,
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

  const startEditComment = (comment: SuggestionComment) => {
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

    try {
      const updated = await updateSuggestionComment(commentId, trimmed);
      setComments((prev) => prev.map((comment) => (comment.id === commentId ? updated : comment)));
      cancelEditComment();
    } catch (err) {
      setEditingError(err instanceof Error ? err.message : '댓글 수정에 실패했습니다.');
    }
  };

  /**
   * 건의글 삭제 — 작성자 본인 또는 관리자(서버 규칙과 같다). 수정은 본인만이라 버튼을 따로 두지 않는다.
   * 지우면 댓글까지 함께 사라지므로 확인창에서 그 점을 말한다.
   */
  const handleDeletePost = async () => {
    if (!post) return;
    if (!window.confirm('이 건의글을 삭제할까요? 달린 댓글도 함께 지워지고 되돌릴 수 없어요.')) return;
    try {
      await deleteSuggestion(post.id);
      navigate('/community/suggestions');
    } catch (err) {
      setError(err instanceof Error ? err.message : '건의글 삭제에 실패했습니다.');
    }
  };

  const handleDeleteComment = async (commentId: string) => {
    if (!window.confirm('이 댓글을 삭제할까요?')) return;
    try {
      await deleteSuggestionComment(commentId);
      setComments((prev) => prev.filter((comment) => comment.id !== commentId));
    } catch (err) {
      setCommentError(err instanceof Error ? err.message : '댓글 삭제에 실패했습니다.');
    }
  };

  if (error) {
    return (
      <Placeholder title={error}>
        <Link to="/community/suggestions" className="font-semibold text-brand">
          건의게시판 목록으로 돌아가기 →
        </Link>
      </Placeholder>
    );
  }
  if (!post) return null;

  const canDeletePost = isMyContent(user, post.authorNickname) || user?.role === 'ADMIN';

  return (
    <>
      <PageHead
        title={post.title}
        aside={
          <Button className="shrink-0" onClick={() => navigate('/community/suggestions')}>
            <ArrowLeft size={16} weight="bold" />
            건의게시판 목록
          </Button>
        }
        desc={
          <span className="flex flex-wrap items-center gap-2">
            <Chip tone="brand">{SUGGESTION_CATEGORY_META[post.category].label}</Chip>
            <Chip tone={SUGGESTION_STATUS_TONE[post.status]}>{post.status}</Chip>
          </span>
        }
      />

      <Card className="mb-11">
        {/* 자유게시판 상세의 작성자명과 같은 크기로 맞춘다 */}
        <p className="mb-3 text-[20.25px] font-semibold text-ink-2">
          건의자 : <span className="font-bold text-ink">{post.authorNickname}</span>
        </p>
        <p className="whitespace-pre-wrap text-[15px] leading-relaxed text-ink-2">
          {post.content}
        </p>
        {canDeletePost && (
          <div className="mt-4 flex justify-end border-t border-line pt-3">
            <button
              type="button"
              onClick={handleDeletePost}
              className="cursor-pointer rounded-lg px-2.5 py-1 text-[13px] font-semibold text-ink-3 transition-colors hover:bg-up-soft hover:text-up-ink"
            >
              삭제
            </button>
          </div>
        )}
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
              건의자와 관리자만 댓글을 남길 수 있어요.
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {pageComments.map((comment) => {
                const meta = SUGGESTION_COMMENT_AUTHOR_META[comment.authorType];
                const isCommentOwner = isMyContent(user, comment.authorNickname, comment.authorId);
                const canEdit = isCommentOwner;
                const canDelete = isCommentOwner || user?.role === 'ADMIN';
                const isEditing = editingCommentId === comment.id;
                return (
                  <li
                    key={comment.id}
                    // 관리자 답변은 은은한 앰버 톤으로 구분한다 (기존 caution 카드와 같은 어법).
                    // 첫 행 배경이 박스의 둥근 모서리 밖으로 삐져나오지 않도록 위쪽만 같이 굴린다
                    // (아래쪽은 항상 페이지 버튼/입력창이 이어져 박스 끝이 아니다).
                    className={cn(
                      'px-[18px] py-3.5 first:rounded-t-xl',
                      comment.authorType === 'admin' && 'bg-caution-soft',
                    )}
                  >
                    <div className="mb-1.5 flex items-center gap-2">
                      <Chip tone={meta.badgeTone}>{meta.label}</Chip>
                      <span className="text-[13.5px] font-semibold">{comment.authorNickname}</span>
                      <span className="ml-auto shrink-0 text-[12px] text-ink-3">
                        {formatBoardDateTime(comment.createdAt)}
                      </span>
                    </div>
                    {isEditing ? (
                      <div className="flex flex-col gap-2">
                        <textarea
                          aria-label="건의 댓글 수정"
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
                    ) : (
                      <>
                        <p className="whitespace-pre-wrap text-[14px] leading-relaxed text-ink-2">
                          {comment.content}
                        </p>
                        {(canEdit || canDelete) && (
                          <div className="mt-2 flex justify-end gap-1">
                            {canEdit && (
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
                placeholder={`추가 건의사항이나 답변을 남겨주세요. ${COMMENT_LENGTH_HINT}`}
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

            <p className="mt-2 text-[12px] text-ink-3">
              댓글 작성자 유형과 권한은 로그인한 계정의 서버 권한으로 결정됩니다.
            </p>
          </div>
        </div>
      </section>
    </>
  );
}
