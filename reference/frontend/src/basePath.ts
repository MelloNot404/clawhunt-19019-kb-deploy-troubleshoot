/**
 * Derive runtime app base path so the same production dist/ bundle works
 * cleanly at both root (/) and behind a sub-path reverse proxy (/kb/).
 */
export function getAppBase(): string {
  const override = (import.meta.env.VITE_API_BASE as string | undefined)?.trim();
  if (override) {
    return override.replace(/\/+$/, '');
  }
  const viteBase = (import.meta.env.BASE_URL || './').trim();
  if (viteBase && viteBase !== './' && viteBase !== '/') {
    return viteBase.replace(/\/+$/, '');
  }
  const pathname = typeof window !== 'undefined' ? window.location.pathname : '/';
  if (pathname === '/kb' || pathname.startsWith('/kb/')) {
    return '/kb';
  }
  return '';
}

export function resolveApiUrl(path: string): string {
  const clean = path.startsWith('/') ? path : `/${path}`;
  return `${getAppBase()}${clean}`;
}
