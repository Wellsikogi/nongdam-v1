import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowsClockwise, Coins, Plus } from '@phosphor-icons/react';
import type { StapleItem, StapleItemInput } from '../../types';
import { createStaple, fetchStaples, remapStaples, updateStaple } from '../../api/staples';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { cn } from '../../lib/cn';
import InlineSearch from '../../components/common/InlineSearch';
import Button from '../../components/ui/Button';
import Card from '../../components/ui/Card';
import { FilterChip } from '../../components/ui/Chip';
import Pagination from '../../components/ui/Pagination';
import { PageHead, Placeholder } from '../../components/ui/Section';

/**
 * 공산품 단가 — 관리자 화면.
 *
 * 시세를 예측하는 36종 밖의 재료(조미료·계란·두부 등)는 가격이 거의 안 변하는 공산품이라
 * 관리자가 1kg(또는 1L) 단가를 손으로 넣는다. 넣는 순간 레시피 재료비에 고정가로 더해진다
 * (서버가 읽을 때 그램 ÷ 1000 × 단가 로 계산하므로 저장된 값을 다시 만질 일이 없다).
 *
 * 분량 환산은 공통 규칙이다 — 1숟가락 = 15g = 15ml, 1티스푼 = 5, 종이컵 = 180.
 * '1개'로 적힌 재료(계란·두부)만 개당 무게가 필요하다.
 *
 * 목록은 사용 횟수 많은 순이라 위에서부터 채우면 효과가 큰 순서다.
 */
type Filter = 'all' | 'unpriced' | 'priced';
const FILTERS: { key: Filter; label: string }[] = [
  { key: 'unpriced', label: '단가 없음' },
  { key: 'priced', label: '단가 있음' },
  { key: 'all', label: '전체' },
];
const PAGE_SIZE = 40;

const INPUT_CLASS =
  'w-full rounded-[10px] border border-line-strong bg-surface px-3 py-2 text-[13.5px] text-ink outline-none transition ' +
  'placeholder:text-ink-decor focus:border-brand focus:ring-3 focus:ring-brand-soft disabled:opacity-60';

const EMPTY_INPUT: StapleItemInput = {
  name: '',
  aliases: '',
  priceBasis: 'KG',
  pricePerBasis: null,
  gramsPerPiece: null,
};

export default function StaplePricePage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [items, setItems] = useState<StapleItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>('unpriced');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [remapping, setRemapping] = useState(false);

  const isAdmin = user?.role === 'ADMIN';

  useEffect(() => {
    if (!isAdmin) return;
    setLoading(true);
    fetchStaples()
      .then(setItems)
      .catch((err: unknown) =>
        setError(err instanceof Error ? err.message : '단가표를 불러오지 못했습니다.'),
      )
      .finally(() => setLoading(false));
  }, [isAdmin]);

  useEffect(() => {
    setPage(1);
  }, [filter, query]);

  const filtered = useMemo(() => {
    const keyword = query.trim().replace(/\s+/g, '');
    return items.filter((item) => {
      if (filter === 'unpriced' && item.pricePerBasis != null) return false;
      if (filter === 'priced' && item.pricePerBasis == null) return false;
      if (!keyword) return true;
      return `${item.name}${item.aliases}`.replace(/\s+/g, '').includes(keyword);
    });
  }, [items, filter, query]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const current = Math.min(page, totalPages);
  const visible = filtered.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE);
  const pricedCount = items.filter((item) => item.pricePerBasis != null).length;
  const coveredLines = items.reduce((sum, item) => sum + item.usageCount, 0);
  const pricedLines = items
    .filter((item) => item.pricePerBasis != null)
    .reduce((sum, item) => sum + item.usageCount, 0);

  const replace = (updated: StapleItem) =>
    setItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));

  const handleRemap = async () => {
    setRemapping(true);
    try {
      const attached = await remapStaples();
      showToast({
        icon: <ArrowsClockwise size={24} className="shrink-0 text-brand" />,
        message: attached > 0 ? `재료 ${attached}줄을 새로 연결했습니다.` : '새로 연결할 재료가 없습니다.',
      });
      if (attached > 0) setItems(await fetchStaples());
    } catch (err) {
      showToast({
        icon: <ArrowsClockwise size={24} className="shrink-0 text-up-ink" />,
        message: err instanceof Error ? err.message : '다시 매핑에 실패했습니다.',
      });
    } finally {
      setRemapping(false);
    }
  };

  if (!user) {
    return (
      <Placeholder title="로그인이 필요한 화면입니다">
        <Link to="/login" className="font-semibold text-brand">로그인 →</Link>
      </Placeholder>
    );
  }
  if (!isAdmin) {
    return (
      <Placeholder title="관리자만 볼 수 있는 화면입니다">
        <Link to="/recipes" className="font-semibold text-brand">레시피 마당으로 →</Link>
      </Placeholder>
    );
  }

  return (
    <>
      <PageHead
        title="공산품 단가"
        desc={
          loading
            ? '불러오는 중이에요.'
            : `${items.length}항목 중 ${pricedCount}개에 단가가 있어요 · 조미료 재료 ${coveredLines.toLocaleString()}줄 중 ${pricedLines.toLocaleString()}줄이 재료비에 들어갑니다`
        }
      />

      <Card className="mb-5 text-[13px] leading-relaxed text-ink-2">
        <p>
          36종 시세 품목 밖의 재료는 여기 적은 <b>1kg(또는 1L) 단가</b>로 계산돼 재료비에 고정가로 더해집니다.
          분량 환산은 <b>1숟가락 = 15g/15ml · 1티스푼 = 5 · 종이컵 = 180</b> 이고, "1개"로 적힌 재료(계란·두부 등)만
          개당 무게가 필요합니다. 별칭은 레시피 원문의 다른 표기를 이 항목으로 묶습니다 — 별칭을 고친 뒤에는
          <b>다시 매핑</b>을 눌러 안 붙은 재료를 붙입니다.
        </p>
      </Card>

      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-3">
        <div className="flex flex-wrap gap-2">
          {FILTERS.map((entry) => (
            <FilterChip key={entry.key} active={filter === entry.key} onClick={() => setFilter(entry.key)}>
              {entry.label}
            </FilterChip>
          ))}
        </div>
        <div className="min-w-[220px] flex-1">
          <InlineSearch live placeholder="이름·별칭으로 검색" onSearch={setQuery} />
        </div>
        <Button size="sm" variant="outline" disabled={remapping} onClick={handleRemap}>
          <ArrowsClockwise size={15} className="mr-1 inline" /> 다시 매핑
        </Button>
        <Button size="sm" variant="primary" onClick={() => setAdding((prev) => !prev)}>
          <Plus size={15} className="mr-1 inline" /> 항목 추가
        </Button>
        <Link to="/admin/recipes" className="text-[13.5px] text-brand transition-colors hover:text-brand-hover">
          레시피 검수 →
        </Link>
      </div>

      {adding && (
        <StapleForm
          initial={EMPTY_INPUT}
          submitLabel="추가"
          onCancel={() => setAdding(false)}
          onSubmit={async (input) => {
            const created = await createStaple(input);
            setItems((prev) => [created, ...prev]);
            setAdding(false);
            showToast({
              icon: <Coins size={24} weight="duotone" className="shrink-0 text-brand" />,
              message: `${created.name} 항목을 추가하고 재료 ${created.usageCount}줄을 연결했습니다.`,
            });
          }}
        />
      )}

      {loading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 8 }).map((_, i) => (
            <div key={i} className="h-[64px] animate-pulse rounded-xl bg-surface-2" />
          ))}
        </div>
      ) : error ? (
        <Placeholder title="단가표를 불러오지 못했습니다">{error}</Placeholder>
      ) : visible.length === 0 ? (
        <Placeholder title="해당하는 항목이 없어요">
          {filter === 'unpriced' ? '단가가 전부 들어갔어요.' : '다른 필터나 검색어를 골라보세요.'}
        </Placeholder>
      ) : (
        <>
          <div className="hidden grid-cols-[minmax(120px,1.2fr)_minmax(160px,2fr)_72px_120px_100px_64px_72px] gap-2 px-3 pb-1 text-[11.5px] font-semibold text-ink-3 md:grid">
            <span>이름</span>
            <span>별칭 (쉼표 구분)</span>
            <span>기준</span>
            <span className="text-right">1kg·1L 단가(원)</span>
            <span className="text-right">개당 g</span>
            <span className="text-right">사용</span>
            <span />
          </div>
          <ul className="flex flex-col gap-2">
            {visible.map((item) => (
              <li key={item.id}>
                <StapleRow item={item} onSaved={replace} />
              </li>
            ))}
          </ul>
          <Pagination page={current} totalPages={totalPages} onChange={setPage} />
        </>
      )}
    </>
  );
}

/** 한 항목 한 줄 — 값을 고치면 저장 버튼이 켜지고, 저장하면 서버 값으로 갈아 끼운다 */
function StapleRow({ item, onSaved }: { item: StapleItem; onSaved: (item: StapleItem) => void }) {
  const { showToast } = useToast();
  const [draft, setDraft] = useState<StapleItemInput>(toInput(item));
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDraft(toInput(item));
  }, [item]);

  const dirty = JSON.stringify(draft) !== JSON.stringify(toInput(item));

  const save = async () => {
    if (!dirty || saving) return;
    setSaving(true);
    try {
      const updated = await updateStaple(item.id, draft);
      onSaved(updated);
      showToast({
        icon: <Coins size={24} weight="duotone" className="shrink-0 text-brand" />,
        message:
          updated.pricePerBasis != null
            ? `${updated.name} — ${updated.pricePerBasis.toLocaleString()}원/${updated.priceBasis === 'L' ? 'L' : 'kg'} 저장. 재료 ${updated.usageCount}줄에 반영됩니다.`
            : `${updated.name} 저장했습니다.`,
      });
    } catch (err) {
      showToast({
        icon: <Coins size={24} weight="duotone" className="shrink-0 text-up-ink" />,
        message: err instanceof Error && err.message ? err.message : '저장하지 못했습니다.',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card
      className={cn(
        'grid grid-cols-2 gap-2 md:grid-cols-[minmax(120px,1.2fr)_minmax(160px,2fr)_72px_120px_100px_64px_72px] md:items-center',
        item.pricePerBasis == null && 'border-dashed',
      )}
    >
      <input
        value={draft.name}
        disabled={saving}
        onChange={(event) => setDraft({ ...draft, name: event.target.value })}
        className={cn(INPUT_CLASS, 'font-semibold')}
        aria-label="이름"
      />
      <input
        value={draft.aliases}
        disabled={saving}
        onChange={(event) => setDraft({ ...draft, aliases: event.target.value })}
        placeholder="예: 간장, 양조간장"
        className={INPUT_CLASS}
        aria-label="별칭"
      />
      <select
        value={draft.priceBasis}
        disabled={saving}
        onChange={(event) => setDraft({ ...draft, priceBasis: event.target.value as 'KG' | 'L' })}
        className={INPUT_CLASS}
        aria-label="단가 기준"
      >
        <option value="KG">kg</option>
        <option value="L">L</option>
      </select>
      <input
        type="number"
        min={0}
        step={100}
        inputMode="numeric"
        value={draft.pricePerBasis ?? ''}
        disabled={saving}
        onChange={(event) =>
          setDraft({ ...draft, pricePerBasis: event.target.value === '' ? null : Number(event.target.value) })
        }
        onKeyDown={(event) => event.key === 'Enter' && void save()}
        placeholder="미입력"
        className={cn(INPUT_CLASS, 'tnum text-right')}
        aria-label="단가"
      />
      <input
        type="number"
        min={0}
        step={1}
        inputMode="decimal"
        value={draft.gramsPerPiece ?? ''}
        disabled={saving}
        onChange={(event) =>
          setDraft({ ...draft, gramsPerPiece: event.target.value === '' ? null : Number(event.target.value) })
        }
        placeholder="—"
        className={cn(INPUT_CLASS, 'tnum text-right')}
        aria-label="개당 g"
      />
      <span className="tnum text-right text-[13px] text-ink-3">{item.usageCount.toLocaleString()}줄</span>
      <Button size="sm" variant="primary" disabled={!dirty || saving} onClick={() => void save()}>
        저장
      </Button>
    </Card>
  );
}

/** 새 항목 입력 — 줄 편집과 같은 칸 구성 */
function StapleForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial: StapleItemInput;
  submitLabel: string;
  onSubmit: (input: StapleItemInput) => Promise<void>;
  onCancel: () => void;
}) {
  const { showToast } = useToast();
  const [draft, setDraft] = useState<StapleItemInput>(initial);
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    if (!draft.name.trim() || saving) return;
    setSaving(true);
    try {
      await onSubmit(draft);
    } catch (err) {
      showToast({
        icon: <Coins size={24} weight="duotone" className="shrink-0 text-up-ink" />,
        message: err instanceof Error && err.message ? err.message : '추가하지 못했습니다.',
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className="mb-4 grid grid-cols-2 gap-2 border-brand md:grid-cols-[minmax(120px,1.2fr)_minmax(160px,2fr)_72px_120px_100px_auto]">
      <input
        autoFocus
        value={draft.name}
        onChange={(event) => setDraft({ ...draft, name: event.target.value })}
        placeholder="이름 (예: 굴소스)"
        className={cn(INPUT_CLASS, 'font-semibold')}
      />
      <input
        value={draft.aliases}
        onChange={(event) => setDraft({ ...draft, aliases: event.target.value })}
        placeholder="별칭, 쉼표 구분"
        className={INPUT_CLASS}
      />
      <select
        value={draft.priceBasis}
        onChange={(event) => setDraft({ ...draft, priceBasis: event.target.value as 'KG' | 'L' })}
        className={INPUT_CLASS}
      >
        <option value="KG">kg</option>
        <option value="L">L</option>
      </select>
      <input
        type="number"
        min={0}
        step={100}
        value={draft.pricePerBasis ?? ''}
        onChange={(event) =>
          setDraft({ ...draft, pricePerBasis: event.target.value === '' ? null : Number(event.target.value) })
        }
        placeholder="단가(원)"
        className={cn(INPUT_CLASS, 'tnum text-right')}
      />
      <input
        type="number"
        min={0}
        value={draft.gramsPerPiece ?? ''}
        onChange={(event) =>
          setDraft({ ...draft, gramsPerPiece: event.target.value === '' ? null : Number(event.target.value) })
        }
        placeholder="개당 g"
        className={cn(INPUT_CLASS, 'tnum text-right')}
      />
      <div className="col-span-2 flex justify-end gap-2 md:col-span-1">
        <Button size="sm" variant="outline" disabled={saving} onClick={onCancel}>
          취소
        </Button>
        <Button size="sm" variant="primary" disabled={saving || !draft.name.trim()} onClick={() => void submit()}>
          {submitLabel}
        </Button>
      </div>
    </Card>
  );
}

function toInput(item: StapleItem): StapleItemInput {
  return {
    name: item.name,
    aliases: item.aliases,
    priceBasis: item.priceBasis,
    pricePerBasis: item.pricePerBasis,
    gramsPerPiece: item.gramsPerPiece,
  };
}
