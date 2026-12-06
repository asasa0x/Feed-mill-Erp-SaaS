export type AppModule = "admin" | "accountant";
export type ScopeLevel = "organization" | "district" | "branch";

export interface RoleSummary {
  id: string;
  code: string;
  name: string;
  module: AppModule;
  scope_level: ScopeLevel;
  description?: string | null;
  is_system?: boolean;
  is_active?: boolean;
  permissions?: string[];
}

export interface BranchAssignment {
  id: string;
  organization_id: string;
  user_id: string;
  branch_id: string;
  branch_name?: string;
  branch_code?: string;
  is_primary: boolean;
  is_active: boolean;
}

export interface UserProfile {
  id: string;
  organization_id: string;
  auth_user_id: string;
  role_id: string;
  district_id: string | null;
  district_name?: string | null;
  email: string;
  full_name: string;
  phone: string | null;
  job_title: string | null;
  is_active: boolean;
  is_platform_super_admin?: boolean;
  last_login_at: string | null;
  created_at: string | null;
  role?: RoleSummary;
  branch_assignments?: BranchAssignment[];
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  legal_name: string | null;
  registration_number: string | null;
  tax_id: string | null;
  contact_email: string;
  contact_phone: string | null;
  address: string | null;
  country: string;
  currency: string;
  timezone: string;
  status: "active" | "suspended" | "inactive";
  owner_user_id: string | null;
  settings: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
}

export interface SubscriptionInfo {
  id?: string;
  plan_code: string;
  status: string;
  max_branches?: number;
  max_users?: number;
  trial_ends_at?: string | null;
}

export interface District {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  region: string | null;
  description: string | null;
  is_active: boolean;
  branch_count?: number;
  created_at: string | null;
}

export interface Branch {
  id: string;
  organization_id: string;
  district_id: string;
  district_name?: string;
  name: string;
  code: string;
  address: string | null;
  phone: string | null;
  email: string | null;
  branch_type: "mill_branch" | "warehouse" | "distribution_depot" | "head_office";
  is_active: boolean;
  created_at: string | null;
}

export interface PermissionItem {
  id: string;
  code: string;
  name: string;
  module: AppModule;
  category: string;
  description: string | null;
}

export interface AuditLogItem {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  actor_user_id: string | null;
  branch_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
  created_at: string | null;
}

export interface SessionData {
  user: UserProfile;
  organization: Organization;
  module: AppModule;
  scope_level: ScopeLevel;
  is_platform_super_admin?: boolean;
  permissions: string[];
  subscription?: SubscriptionInfo | null;
}
