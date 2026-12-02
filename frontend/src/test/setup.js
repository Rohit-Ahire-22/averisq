import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

class FakeWebSocket {
  constructor(url) {
    this.url = url
    this.readyState = 1
    this.sent = []
    this.listeners = new Map()
    FakeWebSocket.instances.push(this)
    Promise.resolve().then(() => {
      if (this.readyState === 1) this.emit('open')
    })
  }

  addEventListener(type, handler) {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set())
    this.listeners.get(type).add(handler)
  }

  removeEventListener(type, handler) {
    this.listeners.get(type)?.delete(handler)
  }

  send(payload) {
    this.sent.push(payload)
  }

  close() {
    this.readyState = 3
  }

  emit(type, event = {}) {
    this.listeners.get(type)?.forEach((handler) => handler(event))
  }
}

FakeWebSocket.instances = []
globalThis.WebSocket = FakeWebSocket

afterEach(() => {
  cleanup()
  localStorage.clear()
  FakeWebSocket.instances.length = 0
})
