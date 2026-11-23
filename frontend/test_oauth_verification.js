/**
 * Empirical Verification Harness for OAuth2 Callback & State Management
 * 
 * Simulates React Router useSearchParams, AuthContext state storage,
 * and LoginPage error handling under hostile / edge-case inputs.
 */

// Mock localStorage
const createMockLocalStorage = () => {
  let store = {};
  return {
    getItem: (key) => (key in store ? store[key] : null),
    setItem: (key, value) => {
      store[key] = String(value);
    },
    removeItem: (key) => {
      delete store[key];
    },
    clear: () => {
      store = {};
    },
    getStore: () => ({ ...store }),
  };
};

// Simulation of OAuthCallbackPage logic
function simulateOAuthCallbackPage({ url, localStorage, navigateCalls }) {
  const parsedUrl = new URL(url);
  const searchParams = parsedUrl.searchParams;

  const navigate = (to, options) => {
    navigateCalls.push({ to, options });
  };

  const setAuthData = (user, token) => {
    localStorage.setItem('nongdam.user', JSON.stringify(user));
    localStorage.setItem('nongdam.token', token);
  };

  // Logic under test: OAuthCallbackPage.tsx (lines 16-33)
  const error = searchParams.get('error');
  if (error) {
    navigate(`/login?error=${error}`, { replace: true });
    return;
  }

  const token = searchParams.get('token');
  const id = searchParams.get('id');
  const nickname = searchParams.get('nickname');

  if (token && id && nickname) {
    setAuthData({ id, nickname }, token);
    navigate('/', { replace: true });
  } else {
    navigate('/login?error=invalid_token', { replace: true });
  }
}

// Simulation of LoginPage error message resolution
function resolveLoginErrorMessage(errorParam) {
  if (!errorParam) return '';
  return errorParam === 'cancel'
    ? '소셜 로그인이 취소되었습니다.'
    : errorParam === 'invalid_token'
      ? '로그인 처리에 실패했습니다. 다시 시도해주세요.'
      : errorParam === 'access_denied'
        ? '접근이 거부되었습니다.'
        : '소셜 로그인 중 오류가 발생했습니다.';
}

// Test Runner
const tests = [];
function test(name, fn) {
  tests.push({ name, fn });
}

function expect(actual) {
  return {
    toBe(expected) {
      if (actual !== expected) {
        throw new Error(`Expected ${JSON.stringify(expected)} but got ${JSON.stringify(actual)}`);
      }
    },
    toEqual(expected) {
      if (JSON.stringify(actual) !== JSON.stringify(expected)) {
        throw new Error(`Expected ${JSON.stringify(expected)} but got ${JSON.stringify(actual)}`);
      }
    },
    toBeNull() {
      if (actual !== null) {
        throw new Error(`Expected null but got ${JSON.stringify(actual)}`);
      }
    },
    toBeTruthy() {
      if (!actual) {
        throw new Error(`Expected truthy but got ${JSON.stringify(actual)}`);
      }
    },
  };
}

// -------------------------------------------------------------
// Test Suite: OAuth2 Callback Parsing & Edge Cases
// -------------------------------------------------------------

test('1. Standard successful OAuth2 callback', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?token=mock_jwt_123&id=user%40ssafy.com&nickname=%EB%86%8D%EB%8B%B4%EB%9F%AC',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls.length).toBe(1);
  expect(navigateCalls[0].to).toBe('/');
  expect(navigateCalls[0].options).toEqual({ replace: true });

  expect(localStorage.getItem('nongdam.token')).toBe('mock_jwt_123');
  const storedUser = JSON.parse(localStorage.getItem('nongdam.user'));
  expect(storedUser).toEqual({ id: 'demo@example.invalid', nickname: '농담러' });
});

test('2. Korean Hangul & Special Characters & Emojis in Nickname and ID', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  // nickname: "🥕싱싱농부 1호#대박&성공", id: "demo@example.invalid"
  const encodedNickname = encodeURIComponent('🥕싱싱농부 1호#대박&성공');
  const encodedId = encodeURIComponent('demo@example.invalid');

  simulateOAuthCallbackPage({
    url: `http://service.example.invalid/oauth/callback?token=jwt_special&id=${encodedId}&nickname=${encodedNickname}`,
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/');
  expect(localStorage.getItem('nongdam.token')).toBe('jwt_special');
  const storedUser = JSON.parse(localStorage.getItem('nongdam.user'));
  expect(storedUser.id).toBe('demo@example.invalid');
  expect(storedUser.nickname).toBe('🥕싱싱농부 1호#대박&성공');
});

test('3. Missing token parameter -> safe redirect to /login?error=invalid_token', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?id=demo@example.invalid&nickname=농담러',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls.length).toBe(1);
  expect(navigateCalls[0].to).toBe('/login?error=invalid_token');
  expect(navigateCalls[0].options).toEqual({ replace: true });
  expect(localStorage.getItem('nongdam.token')).toBeNull();
  expect(localStorage.getItem('nongdam.user')).toBeNull();
});

test('4. Missing id parameter -> safe redirect to /login?error=invalid_token', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?token=jwt123&nickname=농담러',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=invalid_token');
  expect(localStorage.getItem('nongdam.token')).toBeNull();
});

test('5. Missing nickname parameter -> safe redirect to /login?error=invalid_token', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?token=jwt123&id=demo@example.invalid',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=invalid_token');
  expect(localStorage.getItem('nongdam.token')).toBeNull();
});

test('6. All parameters missing -> safe redirect to /login?error=invalid_token', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=invalid_token');
  expect(localStorage.getItem('nongdam.token')).toBeNull();
});

test('7. Empty string parameters (?token=&id=&nickname=) -> safe redirect to /login?error=invalid_token', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?token=&id=&nickname=',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=invalid_token');
  expect(localStorage.getItem('nongdam.token')).toBeNull();
});

test('8. OAuth error: error=access_denied', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?error=access_denied',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=access_denied');
  expect(navigateCalls[0].options).toEqual({ replace: true });
  expect(localStorage.getItem('nongdam.token')).toBeNull();

  const msg = resolveLoginErrorMessage('access_denied');
  expect(msg).toBe('접근이 거부되었습니다.');
});

test('9. OAuth error: error=cancel', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?error=cancel',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=cancel');
  const msg = resolveLoginErrorMessage('cancel');
  expect(msg).toBe('소셜 로그인이 취소되었습니다.');
});

test('10. Unknown OAuth error code -> fallback message', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?error=server_error',
    localStorage,
    navigateCalls,
  });

  expect(navigateCalls[0].to).toBe('/login?error=server_error');
  const msg = resolveLoginErrorMessage('server_error');
  expect(msg).toBe('소셜 로그인 중 오류가 발생했습니다.');
});

test('11. URL token cleanup verification: replace=true and route navigation to /', () => {
  const localStorage = createMockLocalStorage();
  const navigateCalls = [];

  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?token=secret_jwt_value&id=admin&nickname=관리자',
    localStorage,
    navigateCalls,
  });

  // Verify navigation replaces history with clean root path '/'
  expect(navigateCalls[0].to).toBe('/');
  expect(navigateCalls[0].options.replace).toBe(true);

  // Verify token is no longer in destination URL
  expect(navigateCalls[0].to.includes('secret_jwt_value')).toBe(false);
  expect(navigateCalls[0].to.includes('token=')).toBe(false);
});

test('12. Cross-environment verification: localhost vs production domain', () => {
  // Local environment
  const localStorage1 = createMockLocalStorage();
  const localCalls = [];
  simulateOAuthCallbackPage({
    url: 'http://localhost:5173/oauth/callback?token=jwt_local&id=demo@example.invalid&nickname=로컬유저',
    localStorage: localStorage1,
    navigateCalls: localCalls,
  });
  expect(localCalls[0].to).toBe('/');
  expect(localStorage1.getItem('nongdam.token')).toBe('jwt_local');

  // Prod environment
  const localStorage2 = createMockLocalStorage();
  const prodCalls = [];
  simulateOAuthCallbackPage({
    url: 'http://service.example.invalid/oauth/callback?token=jwt_prod&id=demo@example.invalid&nickname=운영유저',
    localStorage: localStorage2,
    navigateCalls: prodCalls,
  });
  expect(prodCalls[0].to).toBe('/');
  expect(localStorage2.getItem('nongdam.token')).toBe('jwt_prod');
});

// Run all tests
let passed = 0;
let failed = 0;
for (const t of tests) {
  try {
    t.fn();
    console.log(`[PASS] ${t.name}`);
    passed++;
  } catch (err) {
    console.error(`[FAIL] ${t.name}: ${err.message}`);
    failed++;
  }
}

console.log(`\nTotal: ${tests.length}, Passed: ${passed}, Failed: ${failed}`);
if (failed > 0) {
  throw new Error(`${failed} tests failed`);
}
