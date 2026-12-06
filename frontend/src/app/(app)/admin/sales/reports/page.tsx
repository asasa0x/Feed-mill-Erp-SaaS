"use client";

import React from "react";
import { CommercialReportView } from "@/components/commercial/CommercialReportView";

export default function SalesReportsPage() {
  return (
    <CommercialReportView
      title="Sales Reports"
      subtitle="Database-derived sales order totals, customer-wise and product-wise sales, pending orders, dispatch history, and branch-wise comparisons."
      apiBasePath="/api/v1/commercial/sales-reports"
      tabs={[
        { key: "sales-summary", label: "Sales Summary" },
        { key: "customer-wise-sales", label: "Customer-wise" },
        { key: "product-wise-sales", label: "Product-wise" },
        { key: "sales-order-details", label: "SO Details" },
        { key: "pending-sales-orders", label: "Pending SOs" },
        { key: "sales-dispatch", label: "Dispatch Report" },
        { key: "purchase-vs-sales-quantity", label: "Purchase vs Sales Qty" },
        { key: "branch-wise-purchase-sales", label: "Branch-wise" },
        { key: "date-wise-purchase-sales", label: "Date-wise" },
      ]}
    />
  );
}
