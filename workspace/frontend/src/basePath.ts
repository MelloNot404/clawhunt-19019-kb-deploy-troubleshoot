/**
 * BUG 2b: ignores sub-path deployment prefix (/kb/) and always targets domain root.
 */
export function getAppBase(): string {
  return '';
}

export function resolveApiUrl(path: string): string {
  return path.startsWith('/') ? path : `/${path}`;
}
