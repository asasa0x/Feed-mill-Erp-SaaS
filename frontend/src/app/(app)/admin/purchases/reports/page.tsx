"use client";

import React from "react";
import { CommercialReportView } from "@/components/commercial/CommercialReportView";

export default function PurchaseReportsPage() {
  return (
    <CommercialReportView
      title="Purchase Reports"
      subtitle="Database-derived purchase order summaries, supplier totals, goods receiving, partial receipts, and cross-branch purchase vs sales analytics."
      apiBasePath="/api/v1/commercial/reports"
      tabs={[
        { key: "purchase-summary", label: "Purchase Summary" },
        { key: "purchase-order-details", label: "PO Details" },
        { key: "supplier-wise-purchases", label: "Supplier-wise" },
        { key: "purchase-receiving", label: "Receiving Report" },
        { key: "pending-purchase-orders", label: "Pending POs" },
        { key: "partial-receiving", label: "Partial Receiving" },
        { key: "purchase-vs-sales-quantity", label: "Purchase vs Sales Qty" },
        { key: "branch-wise-purchase-sales", label: "Branch-wise" },
        { key: "date-wise-purchase-sales", label: "Date-wise" },
      ]}
    />
  );
}
