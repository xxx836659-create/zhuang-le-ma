/// <reference types="vite/client" />

type SystemInfo = {
  platform: 'windows' | 'macos' | 'linux';
  architecture: string;
  release: string;
  appVersion: string;
  canExecute: boolean;
};

type InstallerLog = { jobId: string; stream: 'stdout' | 'stderr' | 'system'; text: string; timestamp: number };
type InstallerDone = { jobId: string; code: number; signal: string | null; cancelled: boolean; elevated: boolean };
type InstallDirectoryStrategy = { kind: 'msi_property'; package_id: string; property: string; verify_relative_paths: string[] };

interface Window {
  installer?: {
    getSystemInfo(): Promise<SystemInfo>;
    chooseDirectory(): Promise<{ canceled: boolean; path: string | null }>;
    run(request: { script: string; shell: string; displayName: string; elevated: boolean; installDirectory?: string; installDirectoryStrategy?: InstallDirectoryStrategy }): Promise<{ jobId: string; supportsCancel: boolean }>;
    cancel(jobId: string): Promise<{ cancelled: boolean }>;
    onLog(listener: (entry: InstallerLog) => void): () => void;
    onDone(listener: (result: InstallerDone) => void): () => void;
  };
}
