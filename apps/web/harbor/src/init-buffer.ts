import { Buffer } from 'buffer'

// App dependencies use Buffer during module evaluation.
Object.defineProperty(globalThis, 'Buffer', { value: Buffer, writable: true })
