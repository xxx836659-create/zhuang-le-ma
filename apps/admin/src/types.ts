export type Plan = {
  id: string;
  display_name: string;
  software: string;
  version: string;
  platform: string;
  architecture: string;
  markdown: string;
  source: string;
  status: 'active' | 'hidden' | 'archived';
  use_count: number;
  updated_at: string;
};

export type Feedback = {
  id: string;
  plan_id: string;
  client_id: string;
  display_name: string;
  version: string;
  platform: string;
  rating: 'effective' | 'ineffective';
  comment: string;
  status: 'new' | 'reviewed' | 'resolved';
  created_at: string;
};

export type Client = {
  id: string;
  platform: string;
  architecture: string;
  app_version: string;
  first_seen: string;
  last_seen: string;
};

export type Summary = {
  plans: { total: number; uses: number };
  feedback: { total: number; effective: number | null; pending: number | null };
  users: { total: number };
};
