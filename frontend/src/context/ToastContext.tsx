import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import ToastViewport from '../components/common/ToastViewport';

export interface ToastPayload {
  /** 왼쪽에 놓일 아이콘 엘리먼트 (ProduceIcon, Bell 아이콘 등) */
  icon: ReactNode;
  message: string;
  /** 오른쪽 액션 링크 문구. 갈 만한 다른 화면이 있을 때만 넣는다. */
  actionLabel?: string;
  /**
   * 클릭 시 이동할 경로. '/#id' 형태의 해시는 같은 페이지면 스크롤, 아니면 이동 후 스크롤한다.
   * 내 정보 변경처럼 결과가 이미 화면에 보이면 비워두고 문구만 띄운다.
   */
  actionTo?: string;
}

interface ToastContextValue {
  showToast: (toast: ToastPayload) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const AUTO_DISMISS_MS = 3500;

/**
 * 화면 하단에 잠깐 뜨는 안내 토스트 — 관심 품목 추가/해제, 가격 알림 on/off 등
 * "무언가 바뀌었고 관련 화면으로 바로 갈 수 있다"는 알림에 공통으로 쓴다.
 * 처음엔 관심 품목 전용으로 좁혀서 만들었는데, 가격 알림 토글에도 같은 형태가
 * 필요해져서 아이콘·문구·액션을 인자로 받는 범용 버전으로 옮겼다.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastPayload | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout>>(undefined);

  const showToast = useCallback((next: ToastPayload) => {
    clearTimeout(timerRef.current);
    setToast(next);
    timerRef.current = setTimeout(() => setToast(null), AUTO_DISMISS_MS);
  }, []);

  const dismiss = useCallback(() => {
    clearTimeout(timerRef.current);
    setToast(null);
  }, []);

  const value = useMemo(() => ({ showToast }), [showToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastViewport toast={toast} onDismiss={dismiss} />
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    throw new Error('useToast 는 ToastProvider 안에서만 사용할 수 있습니다.');
  }
  return ctx;
}
