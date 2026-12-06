export interface PaginationMeta {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface Supplier {
  id: string;
  branch_id?: string | null;
  branch_name?: string | null;
  supplier_code: string;
  company_name: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  city?: string | null;
  ntn_number?: string | null;
  registration_number?: string | null;
  category: string;
  payment_terms_days: number;
  notes?: string | null;
  is_active: boolean;
  order_count?: number;
}

export interface PurchaseRequisition {
  id: string;
  branch_id: string;
  branch_name?: string;
  requisition_number: string;
  required_date: string;
  priority: string;
  status: string;
  notes?: string | null;
  requested_by_name?: string;
  items?: Array<{
    id: string;
    product_id: string;
    product_name?: string;
    product_sku?: string;
    input_unit: string;
    input_quantity: string;
    quantity_kg: string;
  }>;
}

export interface PurchaseOrderItem {
  id: string;
  product_id: string;
  product_name?: string;
  product_sku?: string;
  input_unit: "KG" | "BAG";
  input_quantity: string;
  packaging_id?: string | null;
  packaging_label_snapshot?: string | null;
  ordered_kg: string;
  received_kg: string;
  rejected_kg: string;
  remaining_kg: string;
  unit_price_per_kg: string;
  discount_pct: string;
  tax_pct: string;
  line_total: string;
}

export interface PurchaseOrder {
  id: string;
  branch_id: string;
  branch_name?: string;
  supplier_id: string;
  supplier_name?: string;
  po_number: string;
  order_date: string;
  expected_delivery_date?: string | null;
  status: string;
  subtotal_amount: string;
  discount_amount: string;
  tax_amount: string;
  total_amount: string;
  notes?: string | null;
  created_by_name?: string;
  items?: PurchaseOrderItem[];
}

export interface PurchaseReceipt {
  id: string;
  purchase_order_id: string;
  po_number?: string;
  supplier_name?: string;
  branch_name?: string;
  warehouse_name?: string;
  receipt_number: string;
  receipt_date?: string;
  supplier_invoice_ref?: string | null;
  vehicle_number?: string | null;
  stock_transaction_id?: string | null;
  total_received_kg: string;
  total_rejected_kg: string;
  received_by_name?: string;
  items?: Array<{
    id: string;
    product_name?: string;
    received_kg: string;
    rejected_kg: string;
    rejection_reason?: string | null;
  }>;
}

export interface Customer {
  id: string;
  branch_id?: string | null;
  branch_name?: string | null;
  customer_code: string;
  business_name: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  billing_address?: string | null;
  delivery_address?: string | null;
  city?: string | null;
  ntn_number?: string | null;
  category: string;
  notes?: string | null;
  is_active: boolean;
  order_count?: number;
}

export interface SalesQuotation {
  id: string;
  branch_id: string;
  branch_name?: string;
  customer_id: string;
  customer_name?: string;
  quotation_number: string;
  quotation_date: string;
  valid_until?: string | null;
  status: string;
  total_amount: string;
  items?: Array<{
    id: string;
    product_name?: string;
    quantity_kg: string;
    unit_price_per_kg: string;
    line_total: string;
  }>;
}

export interface SalesOrderItem {
  id: string;
  product_id: string;
  product_name?: string;
  product_sku?: string;
  input_unit: "KG" | "BAG";
  input_quantity: string;
  packaging_id?: string | null;
  packaging_label_snapshot?: string | null;
  ordered_kg: string;
  dispatched_kg: string;
  remaining_kg: string;
  unit_price_per_kg: string;
  discount_pct: string;
  tax_pct: string;
  line_total: string;
}

export interface SalesOrder {
  id: string;
  branch_id: string;
  branch_name?: string;
  customer_id: string;
  customer_name?: string;
  so_number: string;
  order_date: string;
  expected_delivery_date?: string | null;
  delivery_address?: string | null;
  status: string;
  subtotal_amount: string;
  discount_amount: string;
  tax_amount: string;
  total_amount: string;
  notes?: string | null;
  created_by_name?: string;
  items?: SalesOrderItem[];
}

export interface SalesDispatch {
  id: string;
  sales_order_id: string;
  so_number?: string;
  customer_name?: string;
  branch_name?: string;
  warehouse_name?: string;
  dispatch_number: string;
  dispatch_date?: string;
  delivery_status: "dispatched" | "in_transit" | "delivered";
  vehicle_number?: string | null;
  driver_name?: string | null;
  delivery_address?: string | null;
  stock_transaction_id: string;
  total_dispatched_kg: string;
  dispatched_by_name?: string;
  items?: Array<{
    id: string;
    product_name?: string;
    dispatched_kg: string;
    bag_quantity?: string | null;
    packaging_label_snapshot?: string | null;
  }>;
}
