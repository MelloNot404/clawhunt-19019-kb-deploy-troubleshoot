import { resolveApiUrl } from './basePath';

export interface Article {
  id: number;
  title: string;
  summary: string;
  content: string;
  category: string;
  tags: string[];
  updated_at: string;
  snippet?: string;
}

export interface ArticleListResponse {
  items: Article[];
  total: number;
  limit: number;
  offset: number;
  query: string;
}

export interface MetaResponse {
  categories: string[];
  tags: string[];
  total_articles: number;
}

export interface ReadinessResponse {
  status: string;
  journal_mode?: string | null;
  fts_ready?: boolean;
  article_count?: number;
  reason?: string;
}

export interface ArticlePayload {
  title: string;
  summary: string;
  content: string;
  category: string;
  tags: string[];
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === 'string') msg = data.detail;
      else if (data?.reason) msg = String(data.reason);
    } catch {
      // keep status message
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function fetchReadiness(signal?: AbortSignal): Promise<{ ok: boolean; data: ReadinessResponse }> {
  const res = await fetch(resolveApiUrl('/readyz'), { signal, credentials: 'same-origin' });
  const data = (await res.json().catch(() => ({ status: 'not_ready', reason: `http_${res.status}` }))) as ReadinessResponse;
  return { ok: res.ok, data };
}

export async function fetchMeta(signal?: AbortSignal): Promise<MetaResponse> {
  const res = await fetch(resolveApiUrl('/api/meta'), { signal, credentials: 'same-origin' });
  return parseJsonOrThrow<MetaResponse>(res);
}

export async function fetchArticles(
  params: { q: string; tag: string; category: string; limit?: number; offset?: number },
  signal?: AbortSignal,
): Promise<ArticleListResponse> {
  const qs = new URLSearchParams();
  if (params.q.trim()) qs.set('q', params.q.trim());
  if (params.tag.trim()) qs.set('tag', params.tag.trim());
  if (params.category.trim()) qs.set('category', params.category.trim());
  qs.set('limit', String(params.limit ?? 50));
  qs.set('offset', String(params.offset ?? 0));
  const res = await fetch(resolveApiUrl(`/api/articles?${qs.toString()}`), { signal, credentials: 'same-origin' });
  return parseJsonOrThrow<ArticleListResponse>(res);
}

export async function createArticle(payload: ArticlePayload): Promise<Article> {
  const res = await fetch(resolveApiUrl('/api/articles'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<Article>(res);
}

export async function updateArticle(id: number, payload: Partial<ArticlePayload>): Promise<Article> {
  const res = await fetch(resolveApiUrl(`/api/articles/${id}`), {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<Article>(res);
}

export async function deleteArticle(id: number): Promise<{ deleted: boolean; id: number }> {
  const res = await fetch(resolveApiUrl(`/api/articles/${id}`), {
    method: 'DELETE',
    credentials: 'same-origin',
  });
  return parseJsonOrThrow<{ deleted: boolean; id: number }>(res);
}
