import { FileText, X, HelpCircle, Loader2, AlertTriangle } from 'lucide-react'

function formatSize(bytes) {
  if (bytes == null) return ''
  const kb = bytes / 1024
  return kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(kb))} KB`
}

const number = (n) => (n ?? 0).toLocaleString()
const count = (n, word) => `${number(n)} ${word}${n === 1 ? '' : 's'}`

function DocStatus({ doc }) {
  if (doc.status === 'uploading') {
    return (
      <span className="block text-[9px] text-[var(--text-muted)] font-mono">
        Uploading {doc.progress ?? 0}% · {formatSize(doc.sizeBytes)}
      </span>
    )
  }
  if (doc.status === 'indexing') {
    return (
      <span className="flex items-center gap-1 text-[9px] text-[var(--accent)] font-mono">
        <Loader2 className="w-2.5 h-2.5 animate-spin" aria-hidden="true" /> Indexing · {formatSize(doc.sizeBytes)}
      </span>
    )
  }
  if (doc.status === 'failed') {
    return <span className="block text-[9px] text-[var(--danger)] leading-snug">{doc.error || 'Failed'}</span>
  }
  const parts = [formatSize(doc.sizeBytes)]
  if (doc.pages) parts.push(count(doc.pages, 'page'))
  if (doc.chunks != null) parts.push(count(doc.chunks, 'chunk'))
  return <span className="block text-[9px] text-[var(--text-muted)] font-mono">{parts.join(' · ')}</span>
}

function StatRow({ label, value }) {
  return (
    <div className="flex justify-between items-center gap-3 text-[10px]">
      <span className="text-[var(--text-muted)] shrink-0">{label}</span>
      <span className="text-[var(--text)] font-mono text-right truncate">{value}</span>
    </div>
  )
}

function DocumentPanel({ activeTab, showRightPanel, documents, stats, onDeleteDoc }) {
  return (
    <div className={`${activeTab === 'docs' ? 'flex' : 'hidden'} ${showRightPanel ? 'lg:flex' : 'lg:hidden'} w-full lg:w-80 lg:shrink-0 min-w-0 flex-col bg-[var(--surface-glass-45)] backdrop-blur-2xl border border-[var(--border-subtle)] shadow-2xl rounded-3xl p-4 md:p-5 select-none transition-all duration-500 hover:border-[var(--border-strong)]`}>
      <div className="px-1 text-[10px] font-bold text-[var(--text-subtle)] tracking-widest uppercase mb-4">
        YOUR DOCUMENTS (RAG context)
      </div>

      {/* Files List */}
      <div className="flex-1 overflow-y-auto space-y-2 pr-1">
        {documents.length === 0 ? (
          <div className="h-32 flex flex-col items-center justify-center border border-dashed border-[var(--border-subtle)] rounded-2xl p-4 text-center">
            <HelpCircle className="w-6 h-6 text-[var(--text-faint)] mb-2" />
            <span className="text-[10px] text-[var(--text-subtle)]">No documents yet</span>
            <span className="text-[9px] text-[var(--text-faint)] mt-1">
              Add PDF, .txt or .md files with the paperclip. Answers then search them along with the papers.
            </span>
          </div>
        ) : (
          documents.map(doc => {
            const failed = doc.status === 'failed'
            const tone = failed ? 'var(--danger)' : doc.status === 'ready' ? 'var(--success)' : 'var(--accent)'
            return (
              <div
                key={doc.id}
                className="group flex items-center justify-between px-3.5 py-3 rounded-2xl bg-[var(--chip-fill)] border border-[var(--border-subtle)] transition-all duration-300"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div
                    className="p-2 rounded-xl border shrink-0"
                    style={{
                      color: tone,
                      background: `color-mix(in srgb, ${tone} 14%, transparent)`,
                      borderColor: `color-mix(in srgb, ${tone} 25%, transparent)`,
                    }}
                  >
                    {failed ? <AlertTriangle className="w-4 h-4" /> : <FileText className="w-4 h-4" />}
                  </div>
                  <div className="min-w-0">
                    <span className="block text-xs font-semibold text-[var(--text)] truncate" title={doc.name}>{doc.name}</span>
                    <DocStatus doc={doc} />
                  </div>
                </div>

                {doc.status !== 'uploading' && (
                  <button
                    onClick={() => onDeleteDoc(doc.id)}
                    className="tap-target p-1.5 rounded-lg text-[var(--text-subtle)] hover:text-[var(--danger)] hover:bg-[var(--chip-fill)] transition-all duration-200 cursor-pointer shrink-0"
                    title="Remove document"
                    aria-label={`Remove ${doc.name}`}
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            )
          })
        )}
      </div>

      {/* Vector Store Diagnostics, from GET /index/stats */}
      <div className="mt-4 bg-[var(--chip-fill)] border border-[var(--border-subtle)] rounded-2xl p-3.5 space-y-2">
        {stats ? (
          <>
            <StatRow label="Database Engine" value={stats.engine} />
            <StatRow label="Search" value={stats.search} />
            <StatRow
              label="Embeddings"
              value={stats.embeddingModel ? `${stats.embeddingModel} · ${stats.dimensions}d` : 'Unavailable'}
            />
            <StatRow
              label="IEEE papers"
              value={stats.paperIndexMissing ? 'Index missing' : `${number(stats.papers)} · ${count(stats.paperChunks, 'chunk')}`}
            />
            <StatRow label="Your documents" value={`${number(stats.documents)} · ${count(stats.documentChunks, 'chunk')}`} />
          </>
        ) : (
          <span className="block text-[10px] text-[var(--text-muted)]" role="status">Loading index details...</span>
        )}
      </div>
    </div>
  )
}

export default DocumentPanel
