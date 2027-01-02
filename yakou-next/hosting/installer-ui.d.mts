export function mountInstaller(root: HTMLElement, api: {
  get(path: string, options?: {params?: Record<string, string | number>}): Promise<{data: unknown}>;
  post(path: string, body: unknown): Promise<{data: unknown;status: number}>;
}): () => void;
