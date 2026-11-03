// Chat history and streaming answers from the backend.
import { request, streamRequest } from './client.js'

export const listChats = () => request('/chats').then(d => d.chats)

export const createChat = (title) =>
  request('/chats', { method: 'POST', body: title ? { title } : {} }).then(d => d.chat)

export const renameChat = (id, title) =>
  request(`/chats/${encodeURIComponent(id)}`, { method: 'PATCH', body: { title } }).then(d => d.chat)

export const deleteChat = (id) => request(`/chats/${encodeURIComponent(id)}`, { method: 'DELETE' })

export const listMessages = (id) =>
  request(`/chats/${encodeURIComponent(id)}/messages`).then(d => d.messages)

/**
 * Sends a question and streams the answer.
 * Events: meta {chatId, chat, userMessage, assistantMessageId}, token {text},
 * done {message}, error {error, message}.
 */
export const sendMessage = ({ chatId, message, modelId, tier }, { onEvent, signal }) =>
  streamRequest('/chat', { body: { chatId: chatId ?? null, message, modelId, tier }, signal, onEvent })

// Backend message -> the shape MessageBubble renders.
export function toUiMessage(m) {
  return {
    id: m.id,
    sender: m.role === 'user' ? 'user' : 'ai',
    text: m.content,
    status: m.status,
    sources: m.sources ?? [],
    warnings: m.warnings ?? [],
    timestamp: new Date(m.createdAt),
  }
}
