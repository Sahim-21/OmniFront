import { useState, useRef, useEffect, useCallback } from 'react'
import Sidebar from './components/Sidebar.jsx'
import ChatWindow from './components/ChatWindow.jsx'
import ChatInput from './components/ChatInput.jsx'
import DocumentPanel from './components/DocumentPanel.jsx'
import { useAuth } from './auth/useAuth.js'
import useSpeech from './hooks/useSpeech.js'
import { listChats, createChat, renameChat, deleteChat, listMessages, sendMessage, toUiMessage } from './api/chats.js'
import { listDocuments, uploadDocument, deleteDocument, getIndexStats } from './api/documents.js'
import { TIER_LABELS } from './models/catalog.js'
import ModelSelector from './components/ModelSelector.jsx'
import useModelManager from './hooks/useModelManager.js'
import useDeviceInfo from './hooks/useDeviceInfo.js'
import useDictation, { DICTATION } from './hooks/useDictation.js'
import { useToast } from './toast/useToast.js'
import ErrorBoundary from './components/ErrorBoundary.jsx'
import { FileText, Bot, Menu } from 'lucide-react'
import useMediaQuery from './hooks/useMediaQuery.js'

function App() {
  const { user, logout } = useAuth()
  const speech = useSpeech()
  const { speak, stop, speakingId, autoRead } = speech
  const lastAutoReadId = useRef(null)
  const [input, setInput] = useState('')
  const [messages, setMessages] = useState([])
  const [chatHistory, setChatHistory] = useState([])
  const [chatsLoading, setChatsLoading] = useState(true)
  const [chatsError, setChatsError] = useState('')
  const [documents, setDocuments] = useState([])
  const [indexStats, setIndexStats] = useState(null)

  // Interactive UI states
  const [activeChatId, setActiveChatId] = useState(null)
  const [messagesLoading, setMessagesLoading] = useState(false)
  const [isSending, setIsSending] = useState(false)   // a question is in flight
  const [isWaiting, setIsWaiting] = useState(false)   // ...and no words of the answer have arrived yet
  const skipLoadFor = useRef(null)                    // chat whose messages are already on screen
  const abortRef = useRef(null)
  const renameSavedFor = useRef(null)
  const [editingChatId, setEditingChatId] = useState(null)
  const [editTitleValue, setEditTitleValue] = useState('')
  const [activeTab, setActiveTab] = useState('chat') // 'chat', 'docs' (below lg)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const isDesktop = useMediaQuery('(min-width: 1024px)')
  const closeDrawer = useCallback(() => setDrawerOpen(false), [])
  const [showRightPanel, setShowRightPanel] = useState(true)
  const [showModels, setShowModels] = useState(false)
  const toast = useToast()
  const modelManager = useModelManager({ onError: toast.error, onSuccess: toast.success })
  const device = useDeviceInfo()
  const { activeModel } = modelManager
  // Dictated text is added to whatever is already in the message box.
  const addDictation = useCallback((text) => {
    setInput(prev => (prev.trim() ? `${prev.trim()} ${text}` : text))
  }, [])
  const dictation = useDictation({ onText: addDictation, onError: toast.error, onSuccess: toast.success })
  
  // Auto-read each new AI reply once, after it has finished streaming.
  // `fresh` marks answers completed in this session, so opening an old chat stays quiet.
  useEffect(() => {
    const last = messages[messages.length - 1]
    if (!last || last.sender !== 'ai' || !last.fresh || last.id === lastAutoReadId.current) return
    lastAutoReadId.current = last.id
    if (autoRead) speak(last.id, last.text)
  }, [messages, autoRead, speak])

  const loadChats = useCallback(async () => {
    setChatsLoading(true)
    setChatsError('')
    try {
      setChatHistory(await listChats())
    } catch (err) {
      setChatsError(err.message)
    } finally {
      setChatsLoading(false)
    }
  }, [])

  useEffect(() => {
    loadChats()
  }, [loadChats])

  // Documents from the server; local entries (uploads in progress, failed uploads) stay on top.
  const refreshDocuments = useCallback(async () => {
    try {
      const [docs, stats] = await Promise.all([listDocuments(), getIndexStats()])
      setDocuments(prev => [...prev.filter(d => d.local), ...docs])
      setIndexStats(stats)
    } catch (err) {
      toast.error(err.message)
    }
  }, [toast])

  useEffect(() => {
    refreshDocuments()
  }, [refreshDocuments])

  // While a file is being indexed, check on it every 2 seconds
  const anyIndexing = documents.some(d => d.status === 'indexing')
  useEffect(() => {
    if (!anyIndexing) return
    const timer = setInterval(refreshDocuments, 2000)
    return () => clearInterval(timer)
  }, [anyIndexing, refreshDocuments])

  // Load the messages of the chat being opened
  useEffect(() => {
    if (!activeChatId) return
    if (skipLoadFor.current === activeChatId) {
      skipLoadFor.current = null
      return
    }
    let cancelled = false
    setMessages([])
    setMessagesLoading(true)
    listMessages(activeChatId)
      .then(list => { if (!cancelled) setMessages(list.map(toUiMessage)) })
      .catch(err => { if (!cancelled) toast.error(err.message) })
      .finally(() => { if (!cancelled) setMessagesLoading(false) })
    return () => { cancelled = true }
  }, [activeChatId, toast])

  // Stop an answer that is still streaming (switching chats, logging out...)
  const stopStreaming = () => {
    abortRef.current?.abort()
    abortRef.current = null
  }

  const upsertChat = (chat) => setChatHistory(prev => [chat, ...prev.filter(c => c.id !== chat.id)])

  const openChat = (id) => {
    if (id === activeChatId) return
    stopStreaming()
    setActiveChatId(id)
  }

  // Stop reading if the spoken message is gone (new chat, deleted chat)
  useEffect(() => {
    if (speakingId && !messages.some(m => m.id === speakingId)) stop()
  }, [messages, speakingId, stop])

  const handleLogout = () => {
    stop()
    stopStreaming()
    logout()
  }

  // Handlers
  const handleSend = async (e) => {
    e.preventDefault()
    const query = input.trim()
    if (!query || isSending || !activeModel) return

    const tempUserId = `local-${Date.now()}`
    setMessages(prev => [...prev, { id: tempUserId, sender: 'user', text: query, status: 'sending', timestamp: new Date() }])
    setInput('')
    setIsSending(true)
    setIsWaiting(true)

    const controller = new AbortController()
    abortRef.current = controller
    let aiId = null
    const replaceAi = (fn) => setMessages(prev => prev.map(m => (m.id === aiId ? fn(m) : m)))

    try {
      await sendMessage(
        { chatId: activeChatId, message: query, modelId: activeModel.modelId, tier: activeModel.tier },
        {
          signal: controller.signal,
          onEvent: (name, data) => {
            if (name === 'meta') {
              aiId = data.assistantMessageId
              upsertChat(data.chat)
              if (data.chatId !== activeChatId) {
                skipLoadFor.current = data.chatId
                setActiveChatId(data.chatId)
              }
              setMessages(prev => [
                ...prev.map(m => (m.id === tempUserId ? toUiMessage(data.userMessage) : m)),
                { id: aiId, sender: 'ai', text: '', status: 'streaming', streaming: true, sources: [], timestamp: new Date() },
              ])
            } else if (name === 'token') {
              setIsWaiting(false)
              replaceAi(m => ({ ...m, text: m.text + data.text }))
            } else if (name === 'done') {
              replaceAi(() => ({ ...toUiMessage(data.message), fresh: true }))
            } else if (name === 'error') {
              toast.error(data.error)
              replaceAi(() => toUiMessage(data.message))
            }
          },
        }
      )
    } catch (err) {
      if (err.name === 'AbortError') {
        // Stopped by the user (or by switching chats): keep what was written, marked as stopped.
        // The backend saves the same state, so it looks the same after a refresh.
        if (aiId) replaceAi(m => ({ ...m, streaming: false, status: 'failed', warnings: [{ type: 'stopped' }] }))
        else setMessages(prev => prev.map(m => (m.id === tempUserId ? { ...m, status: 'sent' } : m)))
        return
      }
      toast.error(err.message)
      if (aiId) {
        replaceAi(m => ({ ...m, streaming: false, status: 'failed' }))
      } else {
        // Nothing was saved: take the question back out so it can be sent again.
        setMessages(prev => prev.filter(m => m.id !== tempUserId))
        setInput(current => current || query)
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      setIsSending(false)
      setIsWaiting(false)
    }
  }

  const handleNewChat = async () => {
    stopStreaming()
    try {
      const chat = await createChat()
      setChatHistory(prev => [chat, ...prev])
      skipLoadFor.current = chat.id
      setActiveChatId(chat.id)
      setMessages([])
      renameSavedFor.current = null
      setEditingChatId(chat.id)
      setEditTitleValue(chat.title)
    } catch (err) {
      toast.error(err.message)
    }
  }

  const handleRenameStart = (chat, e) => {
    e.stopPropagation()
    renameSavedFor.current = null
    setEditingChatId(chat.id)
    setEditTitleValue(chat.title)
  }

  const handleRenameSave = () => {
    const id = editingChatId
    // Enter saves and then the input's blur fires too: save once.
    if (!id || renameSavedFor.current === id) return
    renameSavedFor.current = id
    setEditingChatId(null)
    const title = editTitleValue.trim()
    const previous = chatHistory.find(c => c.id === id)
    if (!title || !previous || previous.title === title) return
    setChatHistory(prev => prev.map(c => (c.id === id ? { ...c, title } : c)))
    renameChat(id, title).catch(err => {
      toast.error(err.message)
      setChatHistory(prev => prev.map(c => (c.id === id ? { ...c, title: previous.title } : c)))
    })
  }

  const handleRenameKeyDown = (e) => {
    if (e.key === 'Enter') {
      handleRenameSave()
    } else if (e.key === 'Escape') {
      setEditingChatId(null)
    }
  }

  const handleDeleteChat = (id, e) => {
    e.stopPropagation()
    setChatHistory(prev => prev.filter(item => item.id !== id))
    if (activeChatId === id) {
      stopStreaming()
      setMessages([])
      setActiveChatId(null)
    }
    deleteChat(id).catch(err => {
      toast.error(err.message)
      loadChats()
    })
  }

  const handleDeleteDoc = (id) => {
    const doc = documents.find(d => d.id === id)
    setDocuments(prev => prev.filter(d => d.id !== id))
    if (!doc || doc.local) return   // never reached the server
    deleteDocument(id)
      .then(refreshDocuments)
      .catch(err => {
        toast.error(err.message)
        refreshDocuments()
      })
  }

  const handleFileAttach = (e) => {
    const files = Array.from(e.target.files)
    // Reset the input so the same file can be picked again
    e.target.value = ''
    files.forEach((file, index) => {
      const tempId = `upload-${Date.now()}-${index}`
      const patch = (fields) => setDocuments(prev => prev.map(d => (d.id === tempId ? { ...d, ...fields } : d)))
      setDocuments(prev => [
        { id: tempId, local: true, name: file.name, sizeBytes: file.size, status: 'uploading', progress: 0 },
        ...prev,
      ])
      uploadDocument(file, { onProgress: (progress) => patch({ progress }) })
        .then(doc => {
          setDocuments(prev => prev.map(d => (d.id === tempId ? doc : d)))
          refreshDocuments()
        })
        .catch(err => {
          toast.error(`${file.name}: ${err.message}`)
          patch({ status: 'failed', error: err.message })
        })
    })
  }

  const handleMicClick = () => {
    if (dictation.state === DICTATION.RECORDING) return dictation.stop()
    if (dictation.state === DICTATION.TRANSCRIBING) return
    if (dictation.speech && !dictation.speech.installed) {
      toast.info('Voice dictation needs the speech model. Download it under Voice dictation in Models.')
      setShowModels(true)
      return
    }
    dictation.start()
  }

  return (
    <div className="w-full h-dvh bg-[var(--bg)] p-3 md:p-6 overflow-hidden flex flex-col relative text-[var(--text)] select-none">
      
      {/* Background Ambient Glows */}
      <div className="absolute top-10 left-10 w-[250px] md:w-[450px] h-[250px] md:h-[450px] rounded-full blur-[80px] md:blur-[130px] pointer-events-none ambient-glow-1"></div>
      <div className="absolute bottom-10 right-10 w-[250px] md:w-[450px] h-[250px] md:h-[450px] rounded-full blur-[80px] md:blur-[130px] pointer-events-none ambient-glow-2"></div>

      {/* Mobile / tablet top bar: menu + Chat / Docs tabs */}
      <div className="flex lg:hidden items-center gap-1 mb-3 z-20 bg-[var(--surface-glass-60)] backdrop-blur-xl border border-[var(--border-subtle)] rounded-2xl p-1.5">
        <button
          type="button"
          onClick={() => setDrawerOpen(true)}
          className="tap-target rounded-xl text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--chip-fill)] transition-colors cursor-pointer"
          aria-label="Open conversations menu"
          aria-expanded={drawerOpen}
          aria-controls="sidebar-drawer"
        >
          <Menu className="w-5 h-5" />
        </button>
        {[
          { id: 'chat', label: 'Chat', Icon: Bot },
          { id: 'docs', label: 'Docs', Icon: FileText }
        ].map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setActiveTab(id)}
            aria-pressed={activeTab === id}
            className={`flex-1 min-h-11 flex items-center justify-center gap-2 rounded-xl text-xs font-semibold tracking-wide transition-all duration-300 cursor-pointer ${
              activeTab === id
                ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[var(--accent-border-25)] shadow-lg shadow-[var(--accent-glow-5)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text)] border border-transparent'
            }`}
          >
            <Icon className="w-3.5 h-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* Drawer backdrop (below lg only) */}
      {drawerOpen && (
        <div
          className="fixed inset-0 z-30 bg-[color-mix(in_srgb,var(--bg)_70%,transparent)] backdrop-blur-sm lg:hidden"
          onClick={closeDrawer}
          aria-hidden="true"
        ></div>
      )}

      {/* Main Workspace Frame */}
      <div className="w-full h-full flex gap-3 md:gap-6 overflow-hidden relative pb-20 md:pb-28">
        
        {/* LEFT PANEL: Chat History */}
        <Sidebar
          onOpenModels={() => {
            closeDrawer()
            setShowModels(true)
          }}
          userEmail={user?.email}
          onLogout={handleLogout}
          drawerOpen={drawerOpen && !isDesktop}
          onCloseDrawer={closeDrawer}
          chatHistory={chatHistory}
          chatsLoading={chatsLoading}
          chatsError={chatsError}
          onRetryChats={loadChats}
          activeChatId={activeChatId}
          editingChatId={editingChatId}
          editTitleValue={editTitleValue}
          onEditTitleChange={setEditTitleValue}
          onSelectChat={(id) => {
            openChat(id)
            closeDrawer()
          }}
          onNewChat={() => {
            handleNewChat()
            closeDrawer()
          }}
          onRenameStart={handleRenameStart}
          onRenameSave={handleRenameSave}
          onRenameKeyDown={handleRenameKeyDown}
          onDeleteChat={handleDeleteChat}
        />

        {/* CENTER PANEL: Chat Space */}
        <ErrorBoundary label="The chat view crashed.">
          <ChatWindow
            activeTab={activeTab}
            messages={messages}
            isLoading={isWaiting}
            messagesLoading={messagesLoading}
            modelsLoading={modelManager.loading}
            activeChatId={activeChatId}
            chatHistory={chatHistory}
            showRightPanel={showRightPanel}
            onToggleRightPanel={() => setShowRightPanel(prev => !prev)}
            activeModelLabel={activeModel ? `${activeModel.model.name} · ${TIER_LABELS[activeModel.tier]}` : null}
            onOpenModels={() => setShowModels(true)}
            onSuggest={setInput}
            hasInstalled={modelManager.hasInstalled}
            hasActiveModel={!!activeModel}
            speech={speech}
          />
        </ErrorBoundary>

        {/* RIGHT PANEL: Vector Store/Files */}
        <DocumentPanel
          activeTab={activeTab}
          showRightPanel={showRightPanel}
          documents={documents}
          stats={indexStats}
          onDeleteDoc={handleDeleteDoc}
        />

      </div>

      <ChatInput
        activeTab={activeTab}
        input={input}
        isLoading={isSending}
        dictationState={dictation.state}
        hasActiveModel={!!activeModel}
        onInputChange={setInput}
        onSend={handleSend}
        onStop={stopStreaming}
        onMicClick={handleMicClick}
        onFileAttach={handleFileAttach}
        speech={speech}
      />

      <ErrorBoundary label="The model manager crashed.">
        <ModelSelector
          open={showModels}
          onClose={() => setShowModels(false)}
          manager={modelManager}
          device={device}
          dictation={dictation}
        />
      </ErrorBoundary>

    </div>
  )
}

export default App
