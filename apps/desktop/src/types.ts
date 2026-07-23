export type Platform = 'windows' | 'macos' | 'linux';

export type CatalogItem = {
  id: string;
  name: string;
  category: string;
  source: string;
  versions: string[];
  platforms?: Platform[];
  official_url?: string;
  install_kind?: 'official';
};

export type ParsedSoftware = {
  software: string;
  name: string;
  source: string;
  package_name?: string;
  recognized_by: string;
};

export type VersionInfo = {
  versions: string[];
  stable: string;
  source: string;
  source_detail: string;
  source_url: string;
};

export type InstallDirectoryStrategy = {
  kind: 'msi_property';
  package_id: string;
  property: string;
  verify_relative_paths: string[];
};

export type Plan = {
  id: string;
  display_name: string;
  version: string;
  platform: Platform;
  architecture: string;
  markdown: string;
  script: string;
  script_shell: string;
  source: string;
  cached: boolean;
  install_directory: InstallDirectoryStrategy | null;
};
