export interface RewriteModule {
  key: string;
  name: string;
  legacyPath: string;
  migrateRank: number;
}

export async function getModules(): Promise<RewriteModule[]> {
  const response = await fetch("/api/modules");
  if (!response.ok) {
    throw new Error(`Failed to load module manifest: ${response.status}`);
  }
  return response.json() as Promise<RewriteModule[]>;
}

