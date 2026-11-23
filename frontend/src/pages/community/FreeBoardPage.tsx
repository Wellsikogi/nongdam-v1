import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowRight, EyeSlash, Heart, PencilSimple, PushPin } from '@phosphor-icons/react';
import type { FreeBoardPost, FreeBoardPostPage, FreeBoardSearchField } from '../../types';
import {
  fetchFreeBoardPosts,
  fetchNoticeFreeBoardPosts,
  fetchPopularFreeBoardPosts,
  likeFreeBoardPost,
  unlikeFreeBoardPost,
} from '../../api/freeBoard';
import { formatBoardDateTime } from '../../lib/board';
import { usePostLikeToast } from '../../lib/usePostLikeToast';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import {
  DEFAULT_SEARCH_FIELD,
  POSTS_PER_PAGE,
  SEARCH_FIELD_OPTIONS,
  highlightsTitle,
  isSearchable,
  parseSearchField,
  searchPlaceholder,
} from '../../lib/freeBoard';
import { SEARCH_MAX_LENGTH } from '../../lib/search';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Chip } from '../../components/ui/Chip';
import HighlightText from '../../components/common/HighlightText';
import InlineSearch from '../../components/common/InlineSearch';
import LikeButton from '../../components/common/LikeButton';
import SelectDropdown from '../../components/ui/Dropdown';
import Pagination from '../../components/ui/Pagination';
import Section, { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 자유게시판 — 상단 네비게이션 "커뮤니티 > 자유게시판"
 * 좋아요 여부(하트 채움)는 회원별 상태라 서버 응답의 post.liked 를 그대로 쓴다.
 * 로컬 상태로 들고 있으면 다시 들어왔을 때 초기화돼 이미 누른 글이 빈 하트로 보인다.
 *
 * 검색어·카테고리·페이지는 URL 쿼리스트링에 싣는다 — 글을 열어봤다가 뒤로 와도 보던 검색
 * 결과와 페이지가 유지되고 링크로 공유도 된다(가격정보 페이지와 같은 방식).
 * 검색·페이징은 둘 다 서버가 처리한다 — 페이징만 서버가 하고 화면에서 걸러내면
 * "지금 페이지 안에서만" 검색돼 결과가 누락된다.
 */
export default function FreeBoardPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const showPostLikeToast = usePostLikeToast();
  const { user } = useAuth();
  const { showToast } = useToast();

  // URL 은 사용자가 직접 고칠 수 있어도 공란만 검색어가 아닌 것으로 취급한다
  const rawQuery = searchParams.get('q')?.trim() ?? '';
  const query = isSearchable(rawQuery) ? rawQuery : '';
  const field = parseSearchField(searchParams.get('field'));
  const page = Math.max(1, Number(searchParams.get('page')) || 1);

  const [postPage, setPostPage] = useState<FreeBoardPostPage | null>(null);
  const [popularPosts, setPopularPosts] = useState<FreeBoardPost[]>([]);
  const [noticePosts, setNoticePosts] = useState<FreeBoardPost[]>([]);
  const [loading, setLoading] = useState(true);

  const posts = postPage?.items ?? [];
  const totalPages = postPage?.totalPages ?? 0;

  const loadPosts = useCallback(
    () => fetchFreeBoardPosts({ page, field, q: query }).then(setPostPage),
    [page, field, query],
  );
  const loadPopular = useCallback(() => fetchPopularFreeBoardPosts().then(setPopularPosts), []);

  /** 검색 조건이 바뀌면 페이지는 1로 되돌린다 — 3페이지를 보던 중 검색하면 결과가 비어버린다 */
  const updateParams = ({
    q = query,
    field: nextField = field,
    page: nextPage,
  }: {
    q?: string;
    field?: FreeBoardSearchField;
    page?: number;
  }) => {
    const next: Record<string, string> = {};
    if (q) next.q = q;
    if (nextField !== DEFAULT_SEARCH_FIELD) next.field = nextField;
    if (nextPage && nextPage > 1) next.page = String(nextPage);
    setSearchParams(next);
  };

  /** 검색 실행 — 빈 값은 전체 목록으로 돌아가고, 한 글자 검색어도 허용한다 */
  const handleSearch = (input: string) => {
    const keyword = input.trim();
    updateParams({ q: keyword });
  };

  useEffect(() => {
    setLoading(true);
    loadPosts().finally(() => setLoading(false));
  }, [loadPosts]);

  useEffect(() => {
    loadPopular();
  }, [loadPopular]);

  // 공지는 관리자 글이라 좋아요로 순서가 바뀌지 않는다 — 처음 한 번만 받는다.
  useEffect(() => {
    fetchNoticeFreeBoardPosts()
      .then(setNoticePosts)
      .catch(() => setNoticePosts([]));
  }, []);

  // URL 을 직접 고쳐 없는 페이지로 들어온 경우 마지막 페이지로 당긴다
  useEffect(() => {
    if (postPage && postPage.totalPages > 0 && page > postPage.totalPages) {
      updateParams({ page: postPage.totalPages });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [postPage]);

  /**
   * 좋아요(취소 포함)는 "인기 게시글 상위 5개" 구성 자체가 바뀔 수 있어
   * (순위 밀림, 5위 자리 교체) 단순히 해당 글만 로컬로 갱신하지 않고 두 목록을 다시
   * 불러온다.
   */
  const handleToggleLike = async (post: FreeBoardPost) => {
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
    // 서버 왕복을 기다리지 않고 하트부터 바꿔 눌린 느낌을 준다
    setPostPage((prev) =>
      prev
        ? {
            ...prev,
            items: prev.items.map((item) =>
              item.id === post.id
                ? { ...item, liked: next, likeCount: item.likeCount + (next ? 1 : -1) }
                : item,
            ),
          }
        : prev,
    );
    try {
      const updated = await (next ? likeFreeBoardPost(post.id) : unlikeFreeBoardPost(post.id));
      // 서버 반영 성공 후 실제 응답 상태를 기준으로 안내한다.
      showPostLikeToast(post.title, updated.liked ?? next);
    } catch {
      // 실패해도 아래 재조회가 서버 값으로 되돌려주므로 화면만 원상복구하면 된다
    } finally {
      await Promise.all([loadPosts(), loadPopular()]);
    }
  };

  return (
    <>
      <PageHead
        title="자유게시판"
        desc="장보기 팁, 보관법, 요리 이야기를 자유롭게 나누는 공간입니다."
      />

      {/* 공지 → 인기 → 전체. 공지는 관리자가 쓴 글(서버가 작성자 역할로 가른다)이고, 최신·인기
          목록에서는 빠진다. 없으면 섹션째 감춘다 — 빈 공지 칸은 게시판을 허전하게 만들 뿐이다. */}
      {noticePosts.length > 0 && (
        <Section title="공지사항">
          <ul className="divide-y divide-line overflow-hidden rounded-2xl border border-line bg-surface">
            {noticePosts.map((post) => (
              <li key={post.id}>
                <Link
                  to={`/community/free/${post.id}`}
                  className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-surface-2"
                >
                  <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-caution-soft text-accent-ink">
                    <PushPin size={14} weight="fill" aria-hidden="true" />
                  </span>
                  <span className="min-w-0 flex-1 truncate font-display text-[15px] font-bold">
                    {post.title}
                  </span>
                  <span className="shrink-0 text-[12.5px] font-semibold text-ink-2">{post.authorNickname}</span>
                  <span className="tnum hidden shrink-0 text-[12px] text-ink-3 sm:inline">
                    {formatBoardDateTime(post.updatedAt ?? post.createdAt)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="인기 게시글">
        {loading && popularPosts.length === 0 ? (
          <div className="grid grid-cols-5 gap-3">
            {Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className="h-[108px] animate-pulse rounded-xl bg-surface-2" />
            ))}
          </div>
        ) : popularPosts.length === 0 ? (
          <Placeholder title="아직 인기 게시글이 없습니다.">
            좋아요를 받은 글이 쌓이면 여기에 노출됩니다.
          </Placeholder>
        ) : (
          <div className="grid grid-cols-5 gap-3">
            {popularPosts.map((post) => (
              <Link key={post.id} to={`/community/free/${post.id}`} className="group block">
                <Card interactive className="flex h-full flex-col justify-between gap-2.5">
                  <p className="line-clamp-2 font-display text-[14px] leading-snug font-bold">
                    {post.title}
                  </p>
                  <div className="flex items-end justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-[11.5px] font-semibold text-ink-2">
                        {post.authorNickname}
                      </p>
                      <p className="truncate text-[11px] text-ink-decor">
                        {formatBoardDateTime(post.updatedAt ?? post.createdAt)}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1 text-up">
                      <Heart weight="fill" size={13} />
                      <span className="tnum text-[12px] font-semibold text-up-ink">
                        {post.likeCount}
                      </span>
                    </div>
                  </div>
                </Card>
              </Link>
            ))}
          </div>
        )}
      </Section>

      <Section
        title="전체 글"
        aside={
          <div className="flex w-full max-w-[550px] items-center gap-2">
            <SelectDropdown
              value={field}
              options={SEARCH_FIELD_OPTIONS}
              onChange={(nextField) => {
                updateParams({ field: nextField });
              }}
            />
            {/* key: 검색이 해제되면(전체 목록 복귀) 입력칸에 남은 검색어도 함께 비운다 */}
            <InlineSearch
              key={query}
              size="lg"
              maxLength={SEARCH_MAX_LENGTH}
              placeholder={searchPlaceholder(field)}
              defaultValue={query}
              onSearch={handleSearch}
              className="flex-1"
            />
          </div>
        }
      >
        {query && !loading && (
          <div className="mb-3 flex items-center justify-between gap-4">
            <p className="text-[13.5px] text-ink-2">
              <strong className="font-bold text-brand">{`"${query}"`}</strong> 검색 결과{' '}
              <span className="tnum font-semibold">{postPage?.totalElements ?? 0}</span>건
            </p>
            <button
              type="button"
              onClick={() => handleSearch('')}
              className="flex shrink-0 cursor-pointer items-center gap-1 text-[13px] font-semibold text-brand transition-colors hover:text-brand-hover"
            >
              전체 글 목록으로 돌아가기
              <ArrowRight size={14} weight="bold" />
            </button>
          </div>
        )}

        {loading ? (
          <div className="grid grid-cols-2 gap-2.5">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="h-14 animate-pulse rounded-xl bg-surface-2" />
            ))}
          </div>
        ) : posts.length === 0 ? (
          <Placeholder title={query ? '검색 결과가 없습니다.' : '등록된 게시글이 없습니다.'}>
            {query ? '다른 검색어나 카테고리로 찾아보세요.' : '첫 번째 글을 남겨보세요.'}
          </Placeholder>
        ) : (
          /**
           * 일반 게시판 관례대로 표로 놓는다 (QA) — 번호 · 제목[댓글 수] · 작성자 · 작성일 · 조회 · 좋아요.
           * 예전 2열 그리드는 제목과 작성자만 보여 "어느 글이 먼저인지 · 얼마나 읽혔는지"를 알 수 없었다.
           *
           * 번호는 DB id 가 아니라 **전체에서 몇 번째 글인지**(최신 글이 가장 큰 번호)다.
           * 검색 결과에서는 검색 결과 안의 순번이 된다 — 게시판 관례와 같다.
           * 좁은 화면에서는 조회 · 작성일 열을 숨기고 번호 · 제목 · 작성자 · 좋아요만 남긴다.
           * 열 폭은 머리글 칸에 준다 — table-fixed 는 첫 줄 칸의 폭으로 열을 잡는다.
           * <col> 에 hidden 을 주는 방식은 크로미움이 display:none 을 무시해 좁은 화면에서
           * 빈 열이 남는다.
           */
          <div className="overflow-hidden rounded-2xl border border-line bg-surface">
            <table className="w-full table-fixed border-collapse text-[14px]">
              <thead>
                <tr className="border-b border-line bg-surface-2 text-[12.5px] font-semibold text-ink-3">
                  <th scope="col" className="w-14 py-2.5 text-center">번호</th>
                  <th scope="col" className="py-2.5 text-left">제목</th>
                  <th scope="col" className="w-28 py-2.5 text-left">작성자</th>
                  <th scope="col" className="hidden w-32 py-2.5 text-left sm:table-cell">작성일</th>
                  <th scope="col" className="hidden w-16 py-2.5 text-right sm:table-cell">조회</th>
                  <th scope="col" className="w-20 py-2.5 pr-4 text-right">좋아요</th>
                </tr>
              </thead>
              <tbody>
                {posts.map((post, index) => {
                  const number = (postPage?.totalElements ?? posts.length) - ((page - 1) * (postPage?.size ?? POSTS_PER_PAGE) + index);
                  return (
                    <tr
                      key={post.id}
                      className="border-b border-line transition-colors last:border-0 hover:bg-surface-2"
                    >
                      <td className="tnum py-3 text-center text-[13px] text-ink-3">{number}</td>
                      <td className="py-3 pr-3">
                        <Link
                          to={`/community/free/${post.id}`}
                          className="flex min-w-0 items-center gap-2"
                        >
                          {/* 블라인드 글은 관리자에게만 목록에 남는다 — 일반 글과 섞이지 않도록 표시해준다 */}
                          {post.blinded && (
                            <Chip tone="up" className="shrink-0">
                              <EyeSlash size={12} weight="bold" />
                              블라인드
                            </Chip>
                          )}
                          <span className="min-w-0 truncate font-display text-[15px] font-bold">
                            {query && highlightsTitle(field) ? (
                              <HighlightText text={post.title} keyword={query} />
                            ) : (
                              post.title
                            )}
                          </span>
                          {post.commentCount > 0 && (
                            <span className="tnum shrink-0 text-[12.5px] font-semibold text-brand">
                              [{post.commentCount}]
                            </span>
                          )}
                        </Link>
                      </td>
                      <td className="truncate py-3 pr-2 text-[13px] font-semibold text-ink-2">
                        {post.authorNickname}
                      </td>
                      <td className="tnum hidden py-3 text-[12.5px] text-ink-3 sm:table-cell">
                        {formatBoardDateTime(post.updatedAt ?? post.createdAt)}
                      </td>
                      <td className="tnum hidden py-3 text-right text-[12.5px] text-ink-3 sm:table-cell">
                        {post.viewCount}
                      </td>
                      <td className="py-3 pr-4 text-right">
                        <LikeButton
                          liked={Boolean(post.liked)}
                          count={post.likeCount}
                          onToggle={() => handleToggleLike(post)}
                          layout="inline"
                          className="ml-auto"
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* 페이지 번호는 목록 하단 가운데, 글쓰기 버튼은 같은 줄 오른쪽 끝(헤더에 있던 열 위치 유지) */}
        <div className="relative mt-4 flex min-h-9 items-center justify-center">
          <Pagination
            page={page}
            totalPages={totalPages}
            onChange={(nextPage) => updateParams({ page: nextPage })}
            className="mt-0"
          />
          <Button
            size="sm"
            className="absolute right-0"
            onClick={() => navigate('/community/free/write')}
          >
            <PencilSimple size={16} weight="bold" />
            글쓰기
          </Button>
        </div>
      </Section>
    </>
  );
}
