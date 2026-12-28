import { invoke } from '@tauri-apps/api/core';

// Browser requests stay same-origin and are forwarded by Vite in development.
// Tauri replaces this value with the private sidecar URL.
let baseUrl = '';
let instanceToken = '';

export async function initializeApi(): Promise<void> {
  if (!('__TAURI_INTERNALS__' in window)) return;
  const [url, token] = await invoke<[string, string]>('api_config');
  baseUrl = url;
  instanceToken = token;
}

export function apiUrl(path: string): string { return `${baseUrl}${path}`; }
export function apiHeaders(): Record<string, string> {
  return instanceToken ? { 'X-Nasralgo-Token': instanceToken } : {};
}
