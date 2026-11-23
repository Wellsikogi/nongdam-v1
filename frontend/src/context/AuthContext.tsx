import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import type { User } from '../types';
import * as authApi from '../api/auth';

interface AuthContextValue {
  user: User | null;
  login: (id: string, password: string) => Promise<User>;
  signup: (id: string, password: string, nickname: string, emailVerificationToken: string) => Promise<User>;
  logout: () => void;
  setAuthData: (user: User, token: string) => void;
  /**
   * 로그인 상태를 유지한 채 사용자 정보 일부만 갱신한다.
   * 마이페이지에서 닉네임 · 프로필 사진을 바꾸면 헤더 표시도 같이 바뀌어야 해서 필요하다.
   */
  updateUser: (patch: Partial<User>) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const STORAGE_KEY_USER = 'nongdam.user';
const STORAGE_KEY_TOKEN = 'nongdam.token';

function readStoredUser(): User | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY_USER);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(readStoredUser);

  const setAuthData = useCallback((user: User, token: string) => {
    setUser(user);
    localStorage.setItem(STORAGE_KEY_USER, JSON.stringify(user));
    localStorage.setItem(STORAGE_KEY_TOKEN, token);
  }, []);

  const login = useCallback(async (id: string, password: string) => {
    const res = await authApi.login(id, password);
    setAuthData(res.user, res.accessToken);
    return res.user;
  }, [setAuthData]);

  const signup = useCallback(async (
    id: string,
    password: string,
    nickname: string,
    emailVerificationToken: string,
  ) => {
    const res = await authApi.signup(id, password, nickname, emailVerificationToken);
    setAuthData(res.user, res.accessToken);
    return res.user;
  }, [setAuthData]);

  const logout = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY_USER);
    localStorage.removeItem(STORAGE_KEY_TOKEN);
    // 로그인 상태에 따라 갈라지는 화면(헤더·마이페이지 등)을 전부 초기 상태로
    // 되돌리기 위해 새로고침한다 — setUser(null) 만으로는 미묘하게 남는
    // 컴포넌트 로컬 상태가 있을 수 있다.
    window.location.reload();
  }, []);

  const updateUser = useCallback((patch: Partial<User>) => {
    setUser((prev) => {
      if (!prev) return prev;
      const next = { ...prev, ...patch };
      localStorage.setItem(STORAGE_KEY_USER, JSON.stringify(next));
      return next;
    });
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, login, signup, logout, setAuthData, updateUser }),
    [user, login, signup, logout, setAuthData, updateUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth 는 AuthProvider 안에서만 사용할 수 있습니다.');
  }
  return ctx;
}
