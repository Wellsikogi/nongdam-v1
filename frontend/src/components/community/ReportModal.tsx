import { useEffect, useState } from 'react';
import { Warning } from '@phosphor-icons/react';
import type { ReportReason, ReportTargetType } from '../../types';
import { createReport } from '../../api/reports';
import { REPORT_DETAIL_MAX_LENGTH, REPORT_REASONS, TARGET_TYPE_LABELS } from '../../lib/report';
import Button from '../ui/Button';
import { FieldError } from '../ui/Field';
import { cn } from '../../lib/cn';

interface ReportModalProps {
  targetType: ReportTargetType;
  targetId: string;
  /** 모달 상단에 보여줄 대상 요약 (글 제목 · 댓글 앞부분) */
  targetLabel: string;
  onClose: () => void;
  /**
   * 접수 성공. `blinded` 는 이번 신고로 대상이 가려졌는지 —
   * 상세 화면은 이 값이 true 면 글을 다시 불러 블라인드 안내로 전환한다.
   */
  onSubmitted: (blinded: boolean, message: string) => void;
}

/**
 * 신고 모달 — 사유 하나를 고르고 상세 내용을 덧붙인다.
 *
 * 사유는 라디오지만 버튼처럼 보이게 둔다. 네 개뿐이라 펼쳐두는 편이
 * 셀렉트보다 빠르고, 각 사유의 설명을 같이 읽을 수 있다.
 */
export default function ReportModal({
  targetType,
  targetId,
  targetLabel,
  onClose,
  onSubmitted,
}: ReportModalProps) {
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [detail, setDetail] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // 모달이 떠 있는 동안 Escape 로 닫는다 (탈퇴 모달과 같은 어법)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onClose]);

  const handleSubmit = async () => {
    if (!reason || submitting) return;
    setSubmitting(true);
    setError('');
    try {
      const result = await createReport({ targetType, targetId, reason, detail });
      onSubmitted(result.targetBlinded, result.message);
    } catch (err: unknown) {
      // 중복 신고(409)·이미 블라인드된 대상(409)·로그인 만료(401) 모두
      // 서버 메시지가 그대로 읽히므로 분기 없이 그대로 보여준다.
      setError(err instanceof Error ? err.message : '신고 접수에 실패했습니다.');
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="report-modal-title"
      // 딤 영역을 눌러도 닫는다. 내부 클릭이 올라와 닫히지 않도록 대상을 확인한다.
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-md rounded-2xl bg-surface p-6 shadow-xl">
        <div className="flex items-center gap-2.5 text-up-ink">
          <Warning size={26} weight="fill" />
          <h3 id="report-modal-title" className="text-[18px] font-bold">
            {TARGET_TYPE_LABELS[targetType]} 신고
          </h3>
        </div>

        <p className="mt-3 truncate rounded-lg bg-surface-2 px-3 py-2 text-[13.5px] text-ink-2">
          {targetLabel}
        </p>

        <fieldset className="mt-4">
          <legend className="mb-2 text-[13.5px] font-semibold text-ink-2">
            신고 사유를 선택해주세요
          </legend>
          <div className="flex flex-col gap-1.5">
            {REPORT_REASONS.map((item) => (
              <label
                key={item.value}
                className={cn(
                  'flex cursor-pointer items-start gap-3 rounded-[10px] border px-3.5 py-2.5 transition-colors',
                  reason === item.value
                    ? 'border-brand bg-brand-soft'
                    : 'border-line-strong bg-surface hover:border-brand hover:bg-surface-2',
                )}
              >
                <input
                  type="radio"
                  name="report-reason"
                  value={item.value}
                  checked={reason === item.value}
                  onChange={() => {
                    setReason(item.value);
                    setError('');
                  }}
                  className="mt-1 accent-[var(--ui-brand)]"
                />
                <span>
                  <b className="block text-[14px] font-semibold text-ink">{item.label}</b>
                  <span className="text-[12.5px] text-ink-3">{item.hint}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>

        <div className="mt-4 flex flex-col gap-1.5">
          <label htmlFor="report-detail" className="text-[13.5px] font-semibold text-ink-2">
            상세 내용 <span className="font-normal text-ink-3">(선택)</span>
          </label>
          <textarea
            id="report-detail"
            rows={3}
            maxLength={REPORT_DETAIL_MAX_LENGTH}
            value={detail}
            onChange={(e) => setDetail(e.target.value)}
            placeholder="어떤 점이 문제인지 적어주시면 처리에 도움이 됩니다."
            className="w-full resize-none rounded-[10px] border border-line-strong bg-surface px-3.5 py-3 text-[14px] text-ink outline-none transition placeholder:text-ink-decor focus:border-brand focus:ring-3 focus:ring-brand-soft"
          />
          <span className="self-end text-[12px] text-ink-3">
            {detail.length} / {REPORT_DETAIL_MAX_LENGTH}
          </span>
        </div>

        {error && <FieldError className="mt-2">{error}</FieldError>}

        <div className="mt-5 flex justify-end gap-2.5">
          <Button variant="outline" disabled={submitting} onClick={onClose}>
            취소
          </Button>
          <Button
            disabled={!reason || submitting}
            onClick={handleSubmit}
            className="bg-up text-white hover:bg-up-ink"
          >
            {submitting ? '접수 중...' : '신고하기'}
          </Button>
        </div>
      </div>
    </div>
  );
}
