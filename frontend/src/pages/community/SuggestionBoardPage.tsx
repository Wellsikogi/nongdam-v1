import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CheckCircle, PencilSimple } from '@phosphor-icons/react';
import type { SuggestionPost, SuggestionStatus } from '../../types';
import { fetchSuggestions, updateSuggestionStatus } from '../../api/suggestions';
import {
  SUGGESTION_CATEGORY_META,
  SUGGESTION_REVIEW_CRITERIA,
  SUGGESTION_STATUS_DESCRIPTION,
  SUGGESTION_STATUS_ORDER,
  SUGGESTION_STATUS_TONE,
} from '../../lib/suggestion';
import Button from '../../components/ui/Button';
import { Chip } from '../../components/ui/Chip';
import Section, { Band, PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 건의게시판 — 상단 네비게이션 "커뮤니티 > 건의게시판"
 * TODO(예정):
 *  - 게시글은 기본 비밀글 처리 — 작성자 본인 · 관리자만 상세 조회 가능
 *  - 운영자 답변은 서버 권한에 따라 등록된다
 *
 * 목록과 상태 변경은 백엔드 API를 사용한다. 상태 변경 권한은 서버의 관리자 role로 검증한다.
 */
export default function SuggestionBoardPage() {
  const navigate = useNavigate();
  const [suggestions, setSuggestions] = useState<SuggestionPost[]>([]);
  const [loading, setLoading] = useState(true);
  const [openStatusMenuId, setOpenStatusMenuId] = useState<string | null>(null);
  const [statusUpdatingId, setStatusUpdatingId] = useState<string | null>(null);
  const openMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    fetchSuggestions()
      .then(setSuggestions)
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!openStatusMenuId) return;

    const handlePointerDown = (e: MouseEvent) => {
      if (openMenuRef.current && !openMenuRef.current.contains(e.target as Node)) {
        setOpenStatusMenuId(null);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenStatusMenuId(null);
    };

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [openStatusMenuId]);

  const handleStatusChange = async (postId: string, status: SuggestionStatus) => {
    setOpenStatusMenuId(null);
    setStatusUpdatingId(postId);
    try {
      const updated = await updateSuggestionStatus(postId, status);
      setSuggestions((prev) => prev.map((post) => (post.id === postId ? updated : post)));
    } finally {
      setStatusUpdatingId(null);
    }
  };

  return (
    <>
      <PageHead
        title="건의게시판"
        desc="서비스 개선 아이디어와 불편한 점을 남겨주세요. 운영진이 확인 후 답변드립니다."
      />

      <Section
        title="건의 목록"
        aside={
          <Button size="sm" onClick={() => navigate('/community/suggestions/write')}>
            <PencilSimple size={16} weight="bold" />
            글쓰기
          </Button>
        }
      >
        {loading ? (
          <div className="space-y-2.5">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="h-14 animate-pulse rounded-xl bg-surface-2" />
            ))}
          </div>
        ) : suggestions.length === 0 ? (
          <Placeholder title="등록된 건의가 없습니다.">
            첫 번째 건의를 남겨보세요.
          </Placeholder>
        ) : (
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {suggestions.map((post) => {
              const menuOpen = openStatusMenuId === post.id;
              return (
                <li
                  key={post.id}
                  className="transition-colors first:rounded-t-2xl last:rounded-b-2xl hover:bg-surface-2"
                >
                  <div className="flex items-center gap-3 px-5 py-3.5">
                    <Link
                      to={`/community/suggestions/${post.id}`}
                      className="flex min-w-0 flex-1 items-center gap-3"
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
                      <span className="shrink-0 text-[13px] text-ink-3">
                        {post.authorNickname}
                      </span>
                    </Link>

                    <div
                      className="relative shrink-0"
                      ref={menuOpen ? openMenuRef : undefined}
                    >
                      <button
                        type="button"
                        aria-haspopup="true"
                        aria-expanded={menuOpen}
                        disabled={statusUpdatingId === post.id}
                        onClick={() => setOpenStatusMenuId((prev) => (prev === post.id ? null : post.id))}
                        className="rounded-full transition-opacity disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <Chip tone={SUGGESTION_STATUS_TONE[post.status]}>{post.status}</Chip>
                      </button>

                      {menuOpen && (
                        <div className="absolute right-0 top-full z-10 mt-1.5 w-40 rounded-xl border border-line bg-surface p-1.5 shadow-card">
                          {SUGGESTION_STATUS_ORDER.map((status) => (
                            <button
                              key={status}
                              type="button"
                              onClick={() => handleStatusChange(post.id, status)}
                              className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors hover:bg-surface-2"
                            >
                              <Chip tone={SUGGESTION_STATUS_TONE[status]}>{status}</Chip>
                              {status === post.status && (
                                <CheckCircle size={14} weight="fill" className="ml-auto text-brand" />
                              )}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Section>

      <Section title="건의 상황 안내" tone="accent">
        <Band tone="accent">
          <p className="mb-3 text-[13.5px] text-ink-2">
            건의 목록의 상태 배지는 아래 순서로 진행됩니다. (배지를 클릭하면 관리자가 상태를
            바꿀 수 있어요)
          </p>
          <ul className="flex flex-col gap-3">
            {SUGGESTION_STATUS_ORDER.map((status) => (
              <li key={status} className="flex items-start gap-3">
                <Chip tone={SUGGESTION_STATUS_TONE[status]} className="mt-0.5 shrink-0">
                  {status}
                </Chip>
                <p className="text-[13.5px] leading-relaxed text-ink-2">
                  {SUGGESTION_STATUS_DESCRIPTION[status]}
                </p>
              </li>
            ))}
          </ul>
        </Band>
      </Section>

      {/* 반영 · 반려를 가르는 기준. 상태 안내만 있으면 "왜 반려됐는지"를 알 수 없다. */}
      <Section title="반영 여부는 이렇게 정해요" tone="accent">
        <Band tone="accent">
          <p className="mb-3 text-[13.5px] text-ink-2">
            검토 중인 건의는 아래 기준을 순서대로 살펴 반영 · 반려를 정하고, 결과와 이유를 댓글로
            남겨요.
          </p>
          <ol className="flex flex-col gap-2.5">
            {SUGGESTION_REVIEW_CRITERIA.map((criterion, index) => (
              <li key={criterion.title} className="flex items-start gap-3">
                <span className="tnum mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-accent text-[12px] font-bold text-white">
                  {index + 1}
                </span>
                <p className="text-[13.5px] leading-relaxed text-ink-2">
                  <b className="font-semibold text-ink">{criterion.title}</b> — {criterion.desc}
                </p>
              </li>
            ))}
          </ol>
        </Band>
      </Section>
    </>
  );
}
