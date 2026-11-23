import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { CheckCircle, Heart, WarningCircle } from '@phosphor-icons/react';
import type { FreeBoardPostPage, MyComment, SuggestionPost } from '../../types';
import {
  fetchMyComments,
  fetchMyFreeBoardPosts,
  fetchMySuggestions,
} from '../../api/mypage';
import { formatBoardDateTime } from '../../lib/board';
import { BLINDED_POST_NOTICE } from '../../lib/report';
import { SUGGESTION_CATEGORY_META, SUGGESTION_STATUS_TONE } from '../../lib/suggestion';
import { useAuth } from '../../context/AuthContext';
import { Chip, FilterChip } from '../../components/ui/Chip';
import Pagination from '../../components/ui/Pagination';
import { Placeholder } from '../../components/ui/Section';
import TabPanel from './TabPanel';

type View = 'free' | 'suggestion' | 'comment';

const VIEWS: { key: View; label: string }[] = [
  { key: 'free', label: '자유게시판 게시글' },
  { key: 'suggestion', label: '건의게시판 게시글' },
  { key: 'comment', label: '작성한 댓글' },
];

/** 목록 박스 — 두 게시판 목록과 같은 둥근 테두리 + 행 구분선 */
function ListBox({ children }: { children: React.ReactNode }) {
  return (
    <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">{children}</ul>
  );
}

/** 목록 자리를 잡아두는 로딩 뼈대 */
function RowSkeleton() {
  return (
    <div className="space-y-2.5">
      {Array.from({ length: 3 }).map((_, i) => (
        <div key={i} className="h-14 animate-pulse rounded-xl bg-surface-2" />
      ))}
    </div>
  );
}

/**
 * 마이페이지 '게시글' — 내가 쓴 자유게시판 글 · 건의게시판 글 · 댓글을 전환해 본다.
 *
 * 목록의 생김새와 데이터는 각 게시판 목록 페이지와 같게 맞췄다. 다만 여기서는 행 전체가
 * 상세 페이지로 가는 링크라, 게시판 목록에 있는 좋아요 토글·상태 변경 같은 조작은 넣지 않는다.
 */
export default function MyPostsTab() {
  const { user } = useAuth();
  const [view, setView] = useState<View>('free');

  const [freePage, setFreePage] = useState<FreeBoardPostPage | null>(null);
  const [page, setPage] = useState(1);
  const [freeLoading, setFreeLoading] = useState(true);

  const [suggestions, setSuggestions] = useState<SuggestionPost[]>([]);
  const [comments, setComments] = useState<MyComment[]>([]);
  const [loading, setLoading] = useState(true);

  const nickname = user?.nickname ?? '';
  const freePosts = freePage?.items ?? [];

  // 자유게시판 글은 서버에서 페이지 단위로 받아온다.
  useEffect(() => {
    if (!nickname) return;
    setFreeLoading(true);
    fetchMyFreeBoardPosts(nickname, page)
      .then(setFreePage)
      .finally(() => setFreeLoading(false));
  }, [nickname, page]);

  // 마지막 페이지의 글이 지워져 페이지 수가 줄면 보고 있던 페이지를 당겨준다
  useEffect(() => {
    if (freePage && freePage.totalPages > 0 && page > freePage.totalPages) {
      setPage(freePage.totalPages);
    }
  }, [freePage, page]);

  useEffect(() => {
    if (!nickname) return;
    setLoading(true);
    // 두 요청을 한 덩어리로 묶으면 건의글 요청 하나가 실패할 때
    // 정상 응답한 내 댓글까지 화면에 반영되지 않는다.
    Promise.allSettled([fetchMySuggestions(nickname), fetchMyComments()])
      .then(([suggestionResult, commentResult]) => {
        if (suggestionResult.status === 'fulfilled') setSuggestions(suggestionResult.value);
        if (commentResult.status === 'fulfilled') setComments(commentResult.value);
      })
      .finally(() => setLoading(false));
  }, [nickname]);

  return (
    <TabPanel
      title="내 활동"
      desc="작성한 게시글과 댓글을 확인하고 관리할 수 있습니다."
      aside={VIEWS.map((item) => (
        <FilterChip
          key={item.key}
          active={view === item.key}
          onClick={() => setView(item.key)}
        >
          {item.label}
        </FilterChip>
      ))}
    >
      {view === 'free' ? (
        freeLoading ? (
          <RowSkeleton />
        ) : freePosts.length === 0 ? (
          <Placeholder title="작성한 자유게시판 글이 없습니다.">
            자유게시판에 첫 글을 남겨보세요.
          </Placeholder>
        ) : (
          <>
            <ListBox>
              {freePosts.map((post) => (
              <li
                key={post.id}
                className="transition-colors first:rounded-t-2xl last:rounded-b-2xl hover:bg-surface-2"
              >
                <Link
                  to={`/community/free/${post.id}`}
                  className="flex items-center gap-3 px-5 py-3.5"
                >
                  {/* 자유게시판 목록과 같은 하트 + 개수. 여기서는 표시 전용이다 */}
                  <span className="flex shrink-0 flex-col items-center gap-0.5">
                    <Heart size={20} className="text-ink" />
                    <span className="tnum text-[11px] font-semibold text-ink-3">
                      {post.likeCount}
                    </span>
                  </span>

                  {/* 블라인드 글은 제목이 밀려나지 않도록 제목/안내를 세로로 쌓는다 —
                      안내 문구가 길어 한 줄에 나란히 두면 제목이 거의 잘린다. */}
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-display text-[15px] font-bold">
                      {post.title}
                    </span>
                    {post.blinded && (
                      <span className="mt-0.5 flex items-center gap-1 text-[12.5px] font-semibold text-up-ink">
                        <WarningCircle size={14} weight="fill" className="shrink-0" />
                        {BLINDED_POST_NOTICE}
                      </span>
                    )}
                  </span>

                  <span className="shrink-0 text-right">
                    <span className="block text-[13px] font-semibold text-ink-2">
                      {post.authorNickname}
                    </span>
                    <span className="block text-[11.5px] text-ink-3">
                      {formatBoardDateTime(post.createdAt)}
                    </span>
                  </span>
                </Link>
              </li>
              ))}
            </ListBox>
            {/* 페이지 전환 버튼은 목록 하단 가운데 */}
            <Pagination page={page} totalPages={freePage?.totalPages ?? 0} onChange={setPage} />
          </>
        )
      ) : loading ? (
        <RowSkeleton />
      ) : view === 'suggestion' ? (
        suggestions.length === 0 ? (
          <Placeholder title="작성한 건의글이 없습니다.">
            건의게시판에 의견을 남겨보세요.
          </Placeholder>
        ) : (
          <ListBox>
            {suggestions.map((post) => (
              <li
                key={post.id}
                className="transition-colors first:rounded-t-2xl last:rounded-b-2xl hover:bg-surface-2"
              >
                <Link
                  to={`/community/suggestions/${post.id}`}
                  className="flex items-center gap-3 px-5 py-3.5"
                >
                  <Chip tone="brand">{SUGGESTION_CATEGORY_META[post.category].label}</Chip>
                  <span className="min-w-0 flex-1 truncate font-display text-[15px] font-bold">
                    {post.title}
                  </span>
                  {post.hasAdminReply && (
                    <span className="flex shrink-0 items-center gap-1 text-[12.5px] font-semibold text-accent-ink">
                      <CheckCircle size={14} weight="fill" />
                      관리자 확인
                    </span>
                  )}
                  <span className="shrink-0 text-[13px] text-ink-3">{post.authorNickname}</span>
                  <Chip tone={SUGGESTION_STATUS_TONE[post.status]}>{post.status}</Chip>
                </Link>
              </li>
            ))}
          </ListBox>
        )
      ) : comments.length === 0 ? (
        <Placeholder title="작성한 댓글이 없습니다.">
          게시글에 의견을 남겨보세요.
        </Placeholder>
      ) : (
        <ul className="flex flex-col gap-3">
          {comments.map((comment) => (
            <li key={comment.id}>
              <Link
                to={
                  comment.board === 'free'
                    ? `/community/free/${comment.postId}`
                    : `/community/suggestions/${comment.postId}`
                }
                className="block rounded-xl border border-line bg-surface p-[18px] shadow-card transition-colors hover:bg-surface-2"
              >
                {/* 어느 게시판의 어느 글에 단 댓글인지 작게 먼저 알려준다 */}
                <span className="flex flex-wrap items-center gap-1.5 text-[12px] text-ink-3">
                  <span className="font-semibold text-brand">
                    {comment.board === 'free' ? '자유게시판' : '건의게시판'}
                  </span>
                  <span aria-hidden="true">›</span>
                  <span className="min-w-0 truncate">{comment.postTitle}</span>
                  <span className="ml-auto shrink-0">
                    {formatBoardDateTime(comment.createdAt)}
                  </span>
                </span>
                <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{comment.content}</p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </TabPanel>
  );
}
