export type FormulaStatus = "draft" | "active" | "archived";
export type PlanStatus = "planned" | "approved" | "in_progress" | "completed" | "cancelled";
export type PlanPriority = "low" | "normal" | "high" | "urgent";
export type BatchStatus = "draft" | "approved" | "in_progress" | "paused" | "completed" | "cancelled";
export type QcStatus = "not_required" | "pending" | "passed" | "failed";

export interface ProductionFormulaItem {
  id: string;
  formula_id: string;
  raw_material_id: string;
  raw_material_name?: string;
  raw_material_sku?: string;
  quantity_kg: string;
  percentage: string;
  wastage_allowance_pct: string;
  sort_order: number;
  notes?: string | null;
}

export interface ProductionFormula {
  id: string;
  organization_id: string;
  finished_product_id: string;
  finished_product_name?: string;
  finished_product_sku?: string;
  formula_code: string;
  name: string;
  version_number: number;
  parent_formula_id?: string | null;
  batch_size_kg: string;
  status: FormulaStatus;
  wastage_allowance_pct: string;
  acceptable_variance_pct: string;
  requires_qc: boolean;
  notes?: string | null;
  created_by: string;
  created_by_name?: string;
  approved_at?: string | null;
  created_at?: string | null;
  items?: ProductionFormulaItem[];
}

export interface RequirementItem {
  raw_material_id: string;
  raw_material_name: string;
  raw_material_sku: string;
  formula_percentage: string;
  required_kg: string;
  wastage_allowance_pct: string;
  wastage_allowance_kg: string;
  total_required_kg: string;
  available_kg: string;
  shortage_kg: string;
  is_short: boolean;
  verified_unit_cost_per_kg: string | null;
  estimated_cost: string | null;
}

export interface MaterialRequirementPreview {
  planned_quantity_kg: string;
  expected_output_kg: string;
  wastage_allowance_pct: string;
  has_shortage: boolean;
  estimated_material_cost: string | null;
  all_material_costs_verified: boolean;
  items: RequirementItem[];
}

export interface ProductionPlanItem {
  id: string;
  plan_id: string;
  raw_material_id: string;
  raw_material_name?: string;
  raw_material_sku?: string;
  formula_percentage: string;
  required_kg: string;
  wastage_allowance_kg: string;
  total_required_kg: string;
  available_kg?: string;
  shortage_kg?: string;
  is_short?: boolean;
  source_warehouse_name?: string | null;
}

export interface ProductionPlan {
  id: string;
  branch_id: string;
  branch_name?: string;
  production_warehouse_id: string;
  production_warehouse_name?: string;
  source_warehouse_id?: string | null;
  source_warehouse_name?: string | null;
  finished_product_id: string;
  finished_product_name?: string;
  finished_product_sku?: string;
  formula_id: string;
  formula_code?: string;
  formula_name?: string;
  formula_version_snapshot: number;
  plan_number: string;
  planned_quantity_kg: string;
  expected_output_kg: string;
  wastage_allowance_pct: string;
  priority: PlanPriority;
  scheduled_date: string;
  status: PlanStatus;
  has_shortage?: boolean;
  notes?: string | null;
  created_by_name?: string;
  approved_by_name?: string | null;
  items?: ProductionPlanItem[];
}

export interface ProductionBatch {
  id: string;
  branch_id: string;
  branch_name?: string;
  production_warehouse_id: string;
  production_warehouse_name?: string;
  plan_id?: string | null;
  plan_number?: string | null;
  finished_product_id: string;
  finished_product_name?: string;
  finished_product_sku?: string;
  formula_id: string;
  formula_version_snapshot: number;
  formula_snapshot?: {
    formula_code?: string;
    name?: string;
    version_number?: number;
    batch_size_kg?: string;
    items?: Array<{
      raw_material_id: string;
      raw_material_name: string;
      raw_material_sku: string;
      quantity_kg: string;
      percentage: string;
    }>;
  };
  batch_number: string;
  planned_quantity_kg: string;
  actual_output_kg: string;
  rejected_output_kg: string;
  total_issued_kg: string;
  total_returned_kg: string;
  total_consumed_kg: string;
  total_wastage_kg: string;
  output_variance_kg: string;
  yield_pct: string | null;
  efficiency_pct: string | null;
  acceptable_variance_pct: string;
  variance_flagged: boolean;
  requires_qc: boolean;
  qc_status: QcStatus;
  status: BatchStatus;
  operator_name?: string | null;
  supervisor_name?: string | null;
  started_at?: string | null;
  paused_at?: string | null;
  completed_at?: string | null;
  notes?: string | null;
  created_at?: string | null;
}

export interface ProductionMaterialIssueItem {
  id: string;
  raw_material_id: string;
  raw_material_name?: string;
  raw_material_sku?: string;
  input_unit: "KG" | "BAG";
  input_quantity: string;
  packaging_label_snapshot?: string | null;
  kg_per_bag_snapshot?: string | null;
  bag_quantity?: string | null;
  quantity_kg: string;
  actual_consumed_kg?: string | null;
  unit_cost_per_kg_snapshot?: string | null;
  total_cost_snapshot?: string | null;
}

export interface ProductionMaterialIssue {
  id: string;
  batch_id: string;
  batch_number?: string;
  warehouse_id: string;
  warehouse_name?: string;
  movement_type: "issue" | "additional_issue" | "return";
  reference_number: string;
  stock_transaction_id: string;
  is_reversed: boolean;
  status: "posted" | "reversed";
  reason?: string | null;
  created_by_name?: string;
  created_at?: string | null;
  items?: ProductionMaterialIssueItem[];
}

export interface ProductionOutput {
  id: string;
  batch_id: string;
  batch_number?: string;
  warehouse_id: string;
  warehouse_name?: string;
  finished_product_id: string;
  finished_product_name?: string;
  reference_number: string;
  input_unit: "KG" | "BAG";
  input_quantity: string;
  packaging_label_snapshot?: string | null;
  kg_per_bag_snapshot?: string | null;
  bag_quantity: string;
  good_quantity_kg: string;
  loose_kg: string;
  rejected_quantity_kg: string;
  is_partial: boolean;
  stock_transaction_id?: string | null;
  created_by_name?: string;
  created_at?: string | null;
}

export interface ProductionWastage {
  id: string;
  batch_id: string;
  batch_number?: string;
  product_id: string;
  product_name?: string;
  wastage_stage: "raw_material" | "processing" | "packaging" | "output_reject";
  wastage_kg: string;
  reason: string;
  notes?: string | null;
  recorded_by_name?: string;
  created_at?: string | null;
}

export interface BatchVariance {
  batch_id: string;
  batch_number: string;
  acceptable_variance_pct: string;
  planned_material_total_kg: string;
  actual_material_total_kg: string;
  material_variance_kg: string;
  planned_output_kg: string;
  actual_output_kg: string;
  rejected_output_kg: string;
  total_wastage_kg: string;
  output_variance_kg: string;
  output_variance_pct: string;
  output_exceeds_limit: boolean;
  yield_pct: string | null;
  efficiency_pct: string | null;
  variance_flagged: boolean;
  ingredients: Array<{
    raw_material_id: string;
    raw_material_name: string;
    raw_material_sku: string;
    planned_kg: string;
    issued_kg: string;
    returned_kg: string;
    actual_consumed_kg: string;
    variance_kg: string;
    variance_pct: string;
    exceeds_limit: boolean;
  }>;
}

export interface QualityParameter {
  id: string;
  finished_product_id: string;
  finished_product_name?: string;
  parameter_code: string;
  parameter_name: string;
  unit: string;
  min_value?: string | null;
  max_value?: string | null;
  is_mandatory: boolean;
  is_active: boolean;
}

export interface QualityCheck {
  id: string;
  batch_id: string;
  batch_number?: string;
  finished_product_name?: string;
  inspection_number: string;
  inspection_round: number;
  status: "pending" | "passed" | "failed";
  moisture_pct?: string | null;
  protein_pct?: string | null;
  fat_pct?: string | null;
  fiber_pct?: string | null;
  custom_parameters: Record<string, string>;
  remarks?: string | null;
  inspector_name?: string;
  approved_by_name?: string | null;
  inspected_at?: string | null;
  approved_at?: string | null;
  is_latest: boolean;
}

export interface BatchCosts {
  batch_id: string;
  batch_number: string;
  actual_material_cost_verified: boolean;
  estimated_material_cost: string | null;
  actual_material_cost: string | null;
  additional_actual_expenses: string;
  additional_estimated_expenses: string;
  total_estimated_cost: string | null;
  total_actual_cost: string | null;
  estimated_cost_per_kg: string | null;
  actual_cost_per_kg: string | null;
  records: Array<{
    id: string;
    cost_type: string;
    description: string;
    amount: string;
    is_verified_cost: boolean;
    is_estimated: boolean;
    created_at?: string | null;
  }>;
}

export interface ProductionDashboardData {
  metrics: {
    todays_planned_kg: string;
    todays_completed_kg: string;
    in_progress_batches: number;
    pending_plans: number;
    raw_material_shortage_count: number;
    pending_qc_inspections: number;
    total_wastage_kg: string;
    flagged_variance_batches: number;
    total_batches: number;
  };
  raw_material_shortages: Array<{
    branch_id: string;
    raw_material_id: string;
    raw_material_name: string;
    raw_material_sku: string;
    required_kg: string;
    available_kg: string;
    shortage_kg: string;
  }>;
  output_by_product: Array<{
    finished_product_id: string;
    product_name: string;
    product_sku: string;
    batch_count: number;
    total_output_kg: string;
    total_rejected_kg: string;
  }>;
  recent_activity: Array<{
    id: string;
    entity_type: string;
    action: string;
    actor_name?: string;
    details: Record<string, unknown>;
    created_at?: string | null;
  }>;
}
