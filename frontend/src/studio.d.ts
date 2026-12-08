export function mountStudio(
  root: HTMLElement,
  options?: {
    apiBase?: string;
    accessToken?: () => Promise<string>;
    signOut?: () => Promise<void>;
  },
): () => void;
