import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Article,
  ArticlePayload,
  MetaResponse,
  ReadinessResponse,
  createArticle,
  deleteArticle,
  fetchArticles,
  fetchMeta,
  fetchReadiness,
  updateArticle,
} from './api';
import { getAppBase } from './basePath';

const THEME_KEY = 'kb_theme_v1';
const CATEGORY_OPTIONS = [
  'database',
  'devops',
  'frontend',
  'backend',
  'security',
  'architecture',
  'engineering',
  'postmortem',
  'general',
];

function getInitialTheme(): 'light' | 'dark' {
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === 'dark' || saved === 'light') return saved;
  } catch {
    // ignore storage errors
  }
  return 'light';
}

export default function App() {
  const [theme, setTheme] = useState<'light' | 'dark'>(getInitialTheme);
  const [queryInput, setQueryInput] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('');
  const [selectedTag, setSelectedTag] = useState('');

  const [articles, setArticles] = useState<Article[]>([]);
  const [total, setTotal] = useState(0);
  const [meta, setMeta] = useState<MetaResponse>({ categories: [], tags: [], total_articles: 0 });
  const [ready, setReady] = useState<{ ok: boolean; data: ReadinessResponse } | null>(null);
  const [activeId, setActiveId] = useState<number | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  // Modal state
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Article | null>(null);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [form, setForm] = useState({ title: '', summary: '', content: '', category: 'devops', tags: '' });

  // Delete confirmation state
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [deleting, setDeleting] = useState(false);

  const newBtnRef = useRef<HTMLButtonElement | null>(null);
  const modalTitleRef = useRef<HTMLInputElement | null>(null);
  const lastTriggerRef = useRef<HTMLElement | null>(null);

  const appBase = getAppBase() || '/';

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(queryInput), 180);
    return () => window.clearTimeout(t);
  }, [queryInput]);

  useEffect(() => {
    if (!toast) return;
    const t = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(t);
  }, [toast]);

  const loadHealthAndMeta = useCallback(async (signal?: AbortSignal) => {
    try {
      const [rd, mt] = await Promise.all([fetchReadiness(signal), fetchMeta(signal)]);
      setReady(rd);
      setMeta(mt);
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        setReady({ ok: false, data: { status: 'not_ready', reason: (err as Error).message } });
      }
    }
  }, []);

  const loadList = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchArticles(
          { q: debouncedQuery, tag: selectedTag, category: selectedCategory, limit: 50, offset: 0 },
          signal,
        );
        setArticles(res.items);
        setTotal(res.total);
        setActiveId((prev) => {
          if (prev !== null && res.items.some((it) => it.id === prev)) return prev;
          return res.items[0]?.id ?? null;
        });
      } catch (err) {
        if ((err as Error).name !== 'AbortError') {
          setError((err as Error).message || '加载失败，请重试');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [debouncedQuery, selectedTag, selectedCategory],
  );

  useEffect(() => {
    const ctrl = new AbortController();
    loadHealthAndMeta(ctrl.signal);
    return () => ctrl.abort();
  }, [loadHealthAndMeta]);

  useEffect(() => {
    const ctrl = new AbortController();
    loadList(ctrl.signal);
    return () => ctrl.abort();
  }, [loadList]);

  const closeModal = useCallback(() => {
    setModalOpen(false);
    setEditing(null);
    setFormError(null);
    window.setTimeout(() => lastTriggerRef.current?.focus(), 0);
  }, []);

  useEffect(() => {
    if (!modalOpen && confirmDeleteId === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (modalOpen) closeModal();
        else setConfirmDeleteId(null);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modalOpen, confirmDeleteId, closeModal]);

  useEffect(() => {
    if (modalOpen) {
      window.setTimeout(() => modalTitleRef.current?.focus(), 20);
    }
  }, [modalOpen]);

  const openCreateModal = () => {
    lastTriggerRef.current = newBtnRef.current;
    setEditing(null);
    setForm({ title: '', summary: '', content: '', category: selectedCategory || 'devops', tags: '' });
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (article: Article, triggerEl?: HTMLElement | null) => {
    lastTriggerRef.current = triggerEl || document.activeElement as HTMLElement | null;
    setEditing(article);
    setForm({
      title: article.title,
      summary: article.summary,
      content: article.content,
      category: article.category,
      tags: article.tags.join(', '),
    });
    setFormError(null);
    setModalOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = form.title.trim();
    const content = form.content.trim();
    if (!title || !content) {
      setFormError('标题与正文不能为空');
      return;
    }
    const payload: ArticlePayload = {
      title,
      summary: form.summary.trim(),
      content,
      category: form.category.trim() || 'general',
      tags: form.tags
        .split(/[,，]/)
        .map((t) => t.trim().toLowerCase())
        .filter(Boolean),
    };
    setSaving(true);
    setFormError(null);
    try {
      let saved: Article;
      if (editing) {
        saved = await updateArticle(editing.id, payload);
        setToast({ kind: 'ok', text: `已更新「${saved.title}」` });
      } else {
        saved = await createArticle(payload);
        setToast({ kind: 'ok', text: `已创建「${saved.title}」` });
      }
      setModalOpen(false);
      setEditing(null);
      setActiveId(saved.id);
      await Promise.all([loadList(), loadHealthAndMeta()]);
      window.setTimeout(() => lastTriggerRef.current?.focus(), 0);
    } catch (err) {
      setFormError((err as Error).message || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    setDeleting(true);
    try {
      await deleteArticle(id);
      setConfirmDeleteId(null);
      setToast({ kind: 'ok', text: '文章已删除并同步索引' });
      await Promise.all([loadList(), loadHealthAndMeta()]);
    } catch (err) {
      setToast({ kind: 'err', text: (err as Error).message || '删除失败' });
    } finally {
      setDeleting(false);
    }
  };

  const resetFilters = () => {
    setQueryInput('');
    setDebouncedQuery('');
    setSelectedCategory('');
    setSelectedTag('');
  };

  const activeArticle = articles.find((a) => a.id === activeId) ?? null;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">KB</div>
          <div>
            <h1>Team Knowledge Base</h1>
            <p className="subtitle">FastAPI · SQLite FTS5 WAL · Sub-path <code>{appBase}</code></p>
          </div>
        </div>
        <div className="topbar-actions">
          <span
            className={`status-pill ${ready?.ok ? 'ok' : 'warn'}`}
            data-testid="readiness-pill"
            title={ready?.data.reason || ready?.data.journal_mode || ''}
          >
            <span className="dot" aria-hidden="true" />
            {ready?.ok
              ? `Ready · WAL · ${ready.data.article_count ?? meta.total_articles} 篇`
              : `Not Ready${ready?.data.reason ? ` (${ready.data.reason})` : ''}`}
          </span>
          <button
            type="button"
            className="btn ghost"
            onClick={() => setTheme((prev) => (prev === 'light' ? 'dark' : 'light'))}
            aria-label="切换深浅主题"
            data-testid="theme-toggle"
          >
            {theme === 'light' ? '深色' : '浅色'}
          </button>
          <button
            ref={newBtnRef}
            type="button"
            className="btn primary"
            onClick={openCreateModal}
            data-testid="new-article-btn"
          >
            + 新建文档
          </button>
        </div>
      </header>

      <main className="layout">
        <aside className="sidebar" aria-label="筛选面板">
          <section className="panel">
            <label htmlFor="kb-search" className="panel-title">全文检索 (FTS5)</label>
            <div className="search-wrap">
              <input
                id="kb-search"
                type="search"
                className="input"
                placeholder="搜中文 / English / C++ / &quot;wal-mode&quot;"
                value={queryInput}
                onChange={(e) => setQueryInput(e.target.value)}
                data-testid="search-input"
              />
            </div>
            {(queryInput || selectedCategory || selectedTag) && (
              <button type="button" className="link-btn" onClick={resetFilters} data-testid="reset-filters-btn">
                清除全部筛选
              </button>
            )}
          </section>

          <section className="panel">
            <div className="panel-title">分类</div>
            <div className="chip-group">
              <button
                type="button"
                className={`chip ${selectedCategory === '' ? 'active' : ''}`}
                onClick={() => setSelectedCategory('')}
              >
                全部 ({meta.total_articles})
              </button>
              {meta.categories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  className={`chip ${selectedCategory === cat ? 'active' : ''}`}
                  onClick={() => setSelectedCategory((prev) => (prev === cat ? '' : cat))}
                >
                  {cat}
                </button>
              ))}
            </div>
          </section>

          <section className="panel">
            <div className="panel-title">标签</div>
            <div className="chip-group">
              {meta.tags.map((tag) => (
                <button
                  key={tag}
                  type="button"
                  className={`chip tag ${selectedTag === tag ? 'active' : ''}`}
                  onClick={() => setSelectedTag((prev) => (prev === tag ? '' : tag))}
                  data-testid={`tag-chip-${tag}`}
                >
                  #{tag}
                </button>
              ))}
            </div>
          </section>
        </aside>

        <section className="content-grid">
          <div className="list-col">
            <div className="list-header">
              <span>匹配结果 <strong data-testid="result-count">{total}</strong></span>
              {loading && <span className="muted">同步中…</span>}
            </div>

            {error && (
              <div className="state-box error" role="alert">
                <p>加载失败：{error}</p>
                <button type="button" className="btn ghost" onClick={() => loadList()}>重试</button>
              </div>
            )}

            {!loading && !error && articles.length === 0 && (
              <div className="state-box empty" data-testid="empty-state">
                <p>未找到匹配文档</p>
                <button type="button" className="btn ghost" onClick={resetFilters}>重置筛选</button>
              </div>
            )}

            <ul className="article-list" data-testid="article-list">
              {articles.map((art) => (
                <li key={art.id}>
                  <button
                    type="button"
                    className={`article-card ${activeId === art.id ? 'selected' : ''}`}
                    onClick={() => setActiveId(art.id)}
                    data-testid={`article-item-${art.id}`}
                  >
                    <div className="card-top">
                      <span className="badge">{art.category}</span>
                      <span className="card-date">{art.updated_at.slice(0, 10)}</span>
                    </div>
                    <h3>{art.title}</h3>
                    <p className="card-summary">{art.snippet || art.summary || art.content.slice(0, 110)}</p>
                    {art.tags.length > 0 && (
                      <div className="card-tags">
                        {art.tags.slice(0, 4).map((t) => (
                          <span key={t} className="mini-tag">#{t}</span>
                        ))}
                      </div>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <article className="reader-col" data-testid="reader-pane">
            {activeArticle ? (
              <>
                <div className="reader-head">
                  <div>
                    <span className="badge">{activeArticle.category}</span>
                    <h2>{activeArticle.title}</h2>
                    {activeArticle.summary && <p className="reader-summary">{activeArticle.summary}</p>}
                  </div>
                  <div className="reader-actions">
                    <button
                      type="button"
                      className="btn ghost"
                      onClick={(e) => openEditModal(activeArticle, e.currentTarget)}
                      data-testid="edit-article-btn"
                    >
                      编辑
                    </button>
                    <button
                      type="button"
                      className="btn danger"
                      onClick={() => setConfirmDeleteId(activeArticle.id)}
                      data-testid="delete-article-btn"
                    >
                      删除
                    </button>
                  </div>
                </div>
                <div className="reader-meta">
                  <span>ID #{activeArticle.id}</span>
                  <span>更新于 {activeArticle.updated_at.replace('T', ' ').slice(0, 19)}</span>
                </div>
                <div className="reader-body">{activeArticle.content}</div>
                {activeArticle.tags.length > 0 && (
                  <div className="reader-tags">
                    {activeArticle.tags.map((t) => (
                      <button
                        key={t}
                        type="button"
                        className="chip tag"
                        onClick={() => setSelectedTag(t)}
                      >
                        #{t}
                      </button>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <div className="state-box empty">
                <p>选择左侧文档查看详情，或点击「新建文档」录入知识条目。</p>
              </div>
            )}
          </article>
        </section>
      </main>

      {modalOpen && (
        <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && closeModal()}>
          <div className="modal" role="dialog" aria-modal="true" aria-labelledby="kb-modal-title" data-testid="article-modal">
            <div className="modal-head">
              <h2 id="kb-modal-title">{editing ? '编辑文档' : '新建文档'}</h2>
              <button type="button" className="btn ghost" onClick={closeModal} aria-label="关闭弹窗">✕</button>
            </div>
            <form onSubmit={handleSubmit} className="modal-form">
              <label>
                标题 *
                <input
                  ref={modalTitleRef}
                  className="input"
                  value={form.title}
                  onChange={(e) => setForm({ ...form, title: e.target.value })}
                  required
                  data-testid="input-title"
                />
              </label>
              <label>
                摘要
                <input
                  className="input"
                  value={form.summary}
                  onChange={(e) => setForm({ ...form, summary: e.target.value })}
                  data-testid="input-summary"
                />
              </label>
              <div className="form-row">
                <label>
                  分类
                  <select
                    className="input"
                    value={form.category}
                    onChange={(e) => setForm({ ...form, category: e.target.value })}
                    data-testid="input-category"
                  >
                    {CATEGORY_OPTIONS.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </label>
                <label>
                  标签（逗号分隔）
                  <input
                    className="input"
                    placeholder="sqlite, wal, proxy"
                    value={form.tags}
                    onChange={(e) => setForm({ ...form, tags: e.target.value })}
                    data-testid="input-tags"
                  />
                </label>
              </div>
              <label>
                正文 *
                <textarea
                  className="input textarea"
                  rows={6}
                  value={form.content}
                  onChange={(e) => setForm({ ...form, content: e.target.value })}
                  required
                  data-testid="input-content"
                />
              </label>
              {formError && <div className="form-error" role="alert">{formError}</div>}
              <div className="modal-actions">
                <button type="button" className="btn ghost" onClick={closeModal}>取消</button>
                <button type="submit" className="btn primary" disabled={saving} data-testid="save-article-btn">
                  {saving ? '保存中…' : editing ? '保存修改' : '发布文档'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {confirmDeleteId !== null && (
        <div className="modal-backdrop" onClick={(e) => e.target === e.currentTarget && setConfirmDeleteId(null)}>
          <div className="modal small" role="dialog" aria-modal="true" aria-labelledby="del-title" data-testid="delete-modal">
            <h2 id="del-title">确认删除文档？</h2>
            <p className="muted">删除后主表与 FTS5 检索索引将同步清理，无法撤销。</p>
            <div className="modal-actions">
              <button type="button" className="btn ghost" onClick={() => setConfirmDeleteId(null)}>取消</button>
              <button
                type="button"
                className="btn danger solid"
                disabled={deleting}
                onClick={() => handleDelete(confirmDeleteId)}
                data-testid="confirm-delete-btn"
              >
                {deleting ? '删除中…' : '确认删除'}
              </button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div className={`toast ${toast.kind}`} role="status" data-testid="toast">
          {toast.text}
        </div>
      )}
    </div>
  );
}
