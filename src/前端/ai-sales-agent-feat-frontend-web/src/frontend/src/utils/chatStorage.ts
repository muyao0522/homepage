import type { ChatMessage, ChatSession } from '@/types/chat'

const DB_NAME = 'sg_chat_v1'
const DB_VERSION = 1
const SESSION_STORE = 'sessions'
const MESSAGE_STORE = 'messages'
const SESSION_KEY = 'sg_chat_sessions_v1'
const MESSAGE_KEY = 'sg_chat_messages_v1'

function hasIndexedDb(): boolean {
  return typeof indexedDB !== 'undefined'
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION)
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(SESSION_STORE)) {
        db.createObjectStore(SESSION_STORE, { keyPath: 'id' })
      }
      if (!db.objectStoreNames.contains(MESSAGE_STORE)) {
        const store = db.createObjectStore(MESSAGE_STORE, { keyPath: 'id' })
        store.createIndex('sessionId', 'sessionId', { unique: false })
      }
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error ?? new Error('IndexedDB 打开失败'))
  })
}

function requestAsPromise<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error ?? new Error('IndexedDB 请求失败'))
  })
}

function transactionDone(transaction: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve()
    transaction.onerror = () => reject(transaction.error ?? new Error('IndexedDB 事务失败'))
    transaction.onabort = () => reject(transaction.error ?? new Error('IndexedDB 事务中止'))
  })
}

function readLocal<T>(key: string): T[] {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return []
    const parsed = JSON.parse(raw) as unknown
    return Array.isArray(parsed) ? (parsed as T[]) : []
  } catch {
    return []
  }
}

function writeLocal<T>(key: string, items: T[]): void {
  localStorage.setItem(key, JSON.stringify(items))
}

function sortSessions(a: ChatSession, b: ChatSession): number {
  if (Boolean(a.pinned) !== Boolean(b.pinned)) return a.pinned ? -1 : 1
  return b.updatedAt.localeCompare(a.updatedAt)
}

function sortMessages(a: ChatMessage, b: ChatMessage): number {
  return a.createdAt.localeCompare(b.createdAt)
}

export async function loadSessions(): Promise<ChatSession[]> {
  if (!hasIndexedDb()) {
    return readLocal<ChatSession>(SESSION_KEY).sort(sortSessions)
  }
  const db = await openDb()
  const transaction = db.transaction(SESSION_STORE, 'readonly')
  const request = transaction.objectStore(SESSION_STORE).getAll() as IDBRequest<ChatSession[]>
  const items = await requestAsPromise(request)
  db.close()
  return items.sort(sortSessions)
}

export async function saveSession(session: ChatSession): Promise<void> {
  const plain = JSON.parse(JSON.stringify(session)) as ChatSession
  if (!hasIndexedDb()) {
    const items = readLocal<ChatSession>(SESSION_KEY).filter((item) => item.id !== plain.id)
    writeLocal(SESSION_KEY, [plain, ...items])
    return
  }
  const db = await openDb()
  const transaction = db.transaction(SESSION_STORE, 'readwrite')
  transaction.objectStore(SESSION_STORE).put(plain)
  await transactionDone(transaction)
  db.close()
}

export async function deleteSession(id: string): Promise<void> {
  if (!hasIndexedDb()) {
    writeLocal(
      SESSION_KEY,
      readLocal<ChatSession>(SESSION_KEY).filter((item) => item.id !== id),
    )
    writeLocal(
      MESSAGE_KEY,
      readLocal<ChatMessage>(MESSAGE_KEY).filter((item) => item.sessionId !== id),
    )
    return
  }
  const db = await openDb()
  const transaction = db.transaction([SESSION_STORE, MESSAGE_STORE], 'readwrite')
  transaction.objectStore(SESSION_STORE).delete(id)
  const index = transaction.objectStore(MESSAGE_STORE).index('sessionId')
  const cursorRequest = index.openCursor(IDBKeyRange.only(id))
  cursorRequest.onsuccess = () => {
    const cursor = cursorRequest.result
    if (!cursor) return
    cursor.delete()
    cursor.continue()
  }
  await transactionDone(transaction)
  db.close()
}

export async function loadMessages(sessionId: string): Promise<ChatMessage[]> {
  if (!hasIndexedDb()) {
    return readLocal<ChatMessage>(MESSAGE_KEY)
      .filter((item) => item.sessionId === sessionId)
      .sort(sortMessages)
  }
  const db = await openDb()
  const transaction = db.transaction(MESSAGE_STORE, 'readonly')
  const index = transaction.objectStore(MESSAGE_STORE).index('sessionId')
  const request = index.getAll(sessionId) as IDBRequest<ChatMessage[]>
  const items = await requestAsPromise(request)
  db.close()
  return items.sort(sortMessages)
}

export async function saveMessage(message: ChatMessage): Promise<void> {
  const plain = JSON.parse(JSON.stringify(message)) as ChatMessage
  if (!hasIndexedDb()) {
    const items = readLocal<ChatMessage>(MESSAGE_KEY).filter((item) => item.id !== plain.id)
    writeLocal(MESSAGE_KEY, [...items, plain])
    return
  }
  const db = await openDb()
  const transaction = db.transaction(MESSAGE_STORE, 'readwrite')
  transaction.objectStore(MESSAGE_STORE).put(plain)
  await transactionDone(transaction)
  db.close()
}

export async function clearMessages(sessionId: string): Promise<void> {
  if (!hasIndexedDb()) {
    writeLocal(
      MESSAGE_KEY,
      readLocal<ChatMessage>(MESSAGE_KEY).filter((item) => item.sessionId !== sessionId),
    )
    return
  }
  const db = await openDb()
  const transaction = db.transaction(MESSAGE_STORE, 'readwrite')
  const index = transaction.objectStore(MESSAGE_STORE).index('sessionId')
  const cursorRequest = index.openCursor(IDBKeyRange.only(sessionId))
  cursorRequest.onsuccess = () => {
    const cursor = cursorRequest.result
    if (!cursor) return
    cursor.delete()
    cursor.continue()
  }
  await transactionDone(transaction)
  db.close()
}

export async function clearAllChatData(): Promise<void> {
  if (!hasIndexedDb()) {
    localStorage.removeItem(SESSION_KEY)
    localStorage.removeItem(MESSAGE_KEY)
    return
  }
  const db = await openDb()
  const transaction = db.transaction([SESSION_STORE, MESSAGE_STORE], 'readwrite')
  transaction.objectStore(SESSION_STORE).clear()
  transaction.objectStore(MESSAGE_STORE).clear()
  await transactionDone(transaction)
  db.close()
}
