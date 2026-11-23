import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowSquareOut, ShieldCheck, YoutubeLogo } from '@phosphor-icons/react';
import type { Recipe, RecipeAdminPatch, RecipePage, RecipeReviewFilter } from '../../types';
import { fetchAdminRecipes, updateAdminRecipe } from '../../api/recipes';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { cn } from '../../lib/cn';
import InlineSearch from '../../components/common/InlineSearch';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { Chip, FilterChip } from '../../components/ui/Chip';
import Pagination from '../../components/ui/Pagination';
import { PageHead, Placeholder } from '../../components/ui/Section';
import Switch from '../../components/ui/Switch';

/**
 * 레시피 검수 — 관리자 화면.
 *
 * 시드로 들어온 782건 가운데 사람이 봐야 할 것(검수 메모가 있거나 영상이 없는 것)부터
 * 훑으며 영상 ID 를 넣거나 바꾸고, 노출을 켜고 끄고, 확인이 끝나면 메모를 지운다.
 * 메모를 지우는 것이 '검수 완료'다 — 상태 값을 따로 두지 않는다.
 *
 * 권한 검사는 서버(/api/v1/admin/** → ROLE_ADMIN)가 한다. 여기서 user.role 을 보는 건
 * 일반 회원에게 빈 화면 대신 안내를 보여주기 위한 것이지 보호 장치가 아니다.
 */
const FILTERS: { key: RecipeReviewFilter; label: string; desc: string }[] = [
  { key: 'needs-review', label: '검수 필요', desc: '검수 메모가 있거나 영상이 없는 레시피' },
  { key: 'no-video', label: '영상 없음', desc: '유튜브 영상을 못 찾은 레시피' },
  { key: 'inactive', label: '숨김', desc: '목록에서 숨긴 레시피' },
  { key: 'all', label: '전체', desc: '숨긴 것까지 모든 레시피, 원 글 번호 순' },
];
const PAGE_SIZE = 20;

export default function RecipeReviewPage() {
  const { user } = useAuth();
  const [filter, setFilter] = useState<RecipeReviewFilter>('needs-review');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<RecipePage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // 조건이 바뀌면 1페이지로
  useEffect(() => {
    setPage(1);
  }, [filter, query]);

  const load = useCallback(
    () => fetchAdminRecipes({ filter, q: query, page, size: PAGE_SIZE }).then(setResult),
    [filter, query, page],
  );

  const isAdmin = user?.role === 'ADMIN';
  useEffect(() => {
    if (!isAdmin) return;
    setLoading(true);
    setError(null);
    load()
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : '목록을 불러오지 못했습니다.'),
      )
      .finally(() => setLoading(false));
  }, [isAdmin, load]);

  /** 저장 결과로 그 줄만 바꿔 넣는다 — 목록을 다시 받지 않아 보고 있던 자리가 유지된다 */
  const replaceItem = (updated: Recipe) =>
    setResult((prev) =>
      prev
        ? { ...prev, items: prev.items.map((recipe) => (recipe.id === updated.id ? updated : recipe)) }
        : prev,
    );

  if (!user) {
    return (
      <Placeholder title="로그인이 필요한 화면입니다">
        <Link to="/login" className="font-semibold text-brand">
          로그인 →
        </Link>
      </Placeholder>
    );
  }
  if (!isAdmin) {
    return (
      <Placeholder title="관리자만 볼 수 있는 화면입니다">
        <Link to="/recipes" className="font-semibold text-brand">
          레시피 마당으로 →
        </Link>
      </Placeholder>
    );
  }

  const current = FILTERS.find((entry) => entry.key === filter);
  const items = result?.items ?? [];

  return (
    <>
      <PageHead
        title="레시피 검수"
        desc={
          loading
            ? '불러오는 중이에요.'
            : `${current?.desc ?? ''} · ${(result?.totalElements ?? 0).toLocaleString()}건`
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="flex flex-wrap gap-2">
          {FILTERS.map((entry) => (
            <FilterChip
              key={entry.key}
              active={filter === entry.key}
              onClick={() => setFilter(entry.key)}
            >
              {entry.label}
            </FilterChip>
          ))}
        </div>
        <div className="min-w-[240px] flex-1">
          <InlineSearch placeholder="제목으로 검색" onSearch={setQuery} />
        </div>
        <Link
          to="/admin/staples"
          className="text-[13.5px] font-semibold text-brand transition-colors hover:text-brand-hover"
        >
          공산품 단가 →
        </Link>
        <Link
          to="/recipes/all"
          className="text-[13.5px] text-brand transition-colors hover:text-brand-hover"
        >
          전체 레시피 보기 →
        </Link>
      </div>

      {loading ? (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-[132px] animate-pulse rounded-xl bg-surface-2" />
          ))}
        </div>
      ) : error ? (
        <Placeholder title="목록을 불러오지 못했습니다">{error}</Placeholder>
      ) : items.length === 0 ? (
        <Placeholder title="해당하는 레시피가 없어요">
          {filter === 'needs-review'
            ? '검수할 것이 없습니다. 전부 확인했거나 영상이 다 있다는 뜻이에요.'
            : '다른 필터나 검색어를 골라보세요.'}
        </Placeholder>
      ) : (
        <>
          <ul className="flex flex-col gap-3">
            {items.map((recipe) => (
              <li key={recipe.id}>
                <ReviewRow recipe={recipe} onSaved={replaceItem} />
              </li>
            ))}
          </ul>
          <Pagination page={page} totalPages={result?.totalPages ?? 0} onChange={setPage} />
        </>
      )}
    </>
  );
}

const INPUT_CLASS =
  'w-full rounded-[10px] border border-line-strong bg-surface px-3 py-2 text-[13.5px] text-ink outline-none transition ' +
  'placeholder:text-ink-decor focus:border-brand focus:ring-3 focus:ring-brand-soft disabled:opacity-60';

/**
 * 레시피 한 줄 — 왼쪽 썸네일, 가운데 제목·출처·메모·재료, 오른쪽 조작(노출 · 영상 · 검수 완료).
 * 저장은 항목별로 따로 간다(부분 수정). 응답으로 받은 레시피를 부모에게 돌려 그 줄을 갈아 끼운다.
 */
function ReviewRow({ recipe, onSaved }: { recipe: Recipe; onSaved: (recipe: Recipe) => void }) {
  const { showToast } = useToast();
  const [video, setVideo] = useState(recipe.youtubeId ?? '');
  const [saving, setSaving] = useState(false);

  // 다른 조작으로 줄이 갈아 끼워지면 입력창도 서버 값에 맞춘다
  useEffect(() => {
    setVideo(recipe.youtubeId ?? '');
  }, [recipe.youtubeId]);

  const save = async (patch: RecipeAdminPatch, done: string) => {
    if (saving) return;
    setSaving(true);
    try {
      const updated = await updateAdminRecipe(recipe.id, patch);
      onSaved(updated);
      showToast({
        icon: <ShieldCheck size={24} weight="duotone" className="shrink-0 text-brand" />,
        message: `${done} — ${updated.title.length > 18 ? `${updated.title.slice(0, 18)}…` : updated.title}`,
      });
    } catch (err) {
      showToast({
        icon: <ShieldCheck size={24} weight="duotone" className="shrink-0 text-up-ink" />,
        message: err instanceof Error && err.message ? err.message : '저장하지 못했습니다. 잠시 후 다시 시도해주세요.',
      });
    } finally {
      setSaving(false);
    }
  };

  const videoChanged = video.trim() !== (recipe.youtubeId ?? '');
  const active = recipe.active ?? true;

  return (
    <Card className={cn('flex flex-col gap-4 md:flex-row', !active && 'opacity-80')}>
      {/* 썸네일 — 영상이 있으면 유튜브 것, 없으면 자리표시 */}
      <div className="w-full shrink-0 md:w-44">
        {recipe.youtubeId ? (
          <a
            href={`https://www.youtube.com/watch?v=${recipe.youtubeId}`}
            target="_blank"
            rel="noreferrer"
            title="유튜브에서 열기"
          >
            <img
              src={`https://i.ytimg.com/vi/${recipe.youtubeId}/mqdefault.jpg`}
              alt=""
              className="aspect-video w-full rounded-lg object-cover"
            />
          </a>
        ) : (
          <div className="flex aspect-video w-full flex-col items-center justify-center gap-1 rounded-lg border-[1.5px] border-dashed border-line-strong bg-surface-2 text-center">
            <YoutubeLogo size={22} weight="duotone" className="text-ink-decor" />
            <span className="text-[11.5px] text-ink-3">영상 없음</span>
          </div>
        )}
      </div>

      {/* 제목 · 출처 · 메모 · 재료 */}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/recipes/${recipe.id}`}
            state={{ from: '/admin/recipes' }}
            className="font-display text-[15px] font-bold break-keep transition-colors hover:text-brand"
          >
            {recipe.title}
          </Link>
          {!active && <Chip tone="muted">숨김</Chip>}
        </div>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-ink-3">
          <span className="tnum">#{recipe.id}</span>
          {recipe.sourceDate && <span className="tnum">{recipe.sourceDate}</span>}
          {recipe.sourceUrl && (
            <a
              href={recipe.sourceUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-0.5 text-brand hover:text-brand-hover"
            >
              원문 보기 <ArrowSquareOut size={13} />
            </a>
          )}
          <span>재료 {recipe.ingredients.length}개</span>
          <span className="tnum">좋아요 {recipe.likes}</span>
        </p>
        {recipe.reviewNote && (
          <p className="mt-2 inline-block rounded-md bg-amber-50 px-2 py-1 text-[12.5px] text-amber-900">
            {recipe.reviewNote}
          </p>
        )}
        <p className="mt-2 line-clamp-1 text-[12.5px] text-ink-2">
          {recipe.ingredients.map((ingredient) => ingredient.label).join(' · ') || '추적 재료 없음'}
        </p>
      </div>

      {/* 조작 */}
      <div className="flex w-full shrink-0 flex-col gap-3 md:w-[300px]">
        <label className="flex items-center justify-between gap-3 text-[13.5px]">
          <span className="font-semibold text-ink-2">노출 {active ? '켜짐' : '꺼짐'}</span>
          <Switch
            checked={active}
            disabled={saving}
            label={`${recipe.title} 노출`}
            onChange={(next) => save({ isActive: next }, next ? '노출을 켰습니다' : '숨겼습니다')}
          />
        </label>

        <div className="flex flex-col gap-1.5">
          <span className="text-[12.5px] font-semibold text-ink-2">유튜브 영상 ID 또는 URL</span>
          <div className="flex gap-1.5">
            <input
              value={video}
              disabled={saving}
              onChange={(event) => setVideo(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && videoChanged) {
                  void save({ youtubeVideoId: video.trim() }, video.trim() ? '영상을 바꿨습니다' : '영상을 지웠습니다');
                }
              }}
              placeholder="J4vEoFVcguw 또는 youtube.com/…"
              spellCheck={false}
              className={cn(INPUT_CLASS, 'font-mono')}
            />
            <Button
              size="sm"
              variant="primary"
              disabled={saving || !videoChanged}
              onClick={() =>
                save({ youtubeVideoId: video.trim() }, video.trim() ? '영상을 바꿨습니다' : '영상을 지웠습니다')
              }
            >
              저장
            </Button>
          </div>
          {recipe.youtubeId && (
            <button
              type="button"
              disabled={saving}
              onClick={() => save({ youtubeVideoId: '' }, '영상을 지웠습니다')}
              className="self-start text-[12px] text-ink-3 underline-offset-2 hover:text-up-ink hover:underline disabled:opacity-60"
            >
              영상 제거
            </button>
          )}
        </div>

        {recipe.reviewNote && (
          <Button
            size="sm"
            variant="outline"
            disabled={saving}
            onClick={() => save({ reviewNote: '' }, '검수 완료로 표시했습니다')}
          >
            검수 완료 (메모 지우기)
          </Button>
        )}
      </div>
    </Card>
  );
}
