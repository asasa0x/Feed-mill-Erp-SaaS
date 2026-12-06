"use client";

import React from "react";
import { StockMovementView } from "@/components/inventory/StockMovementView";

export default function StockInPage() {
  return (
    <StockMovementView
      mode="stock_in"
      title="Stock In (Receipts)"
      subtitle="Receive raw materials or finished feed into authorized branch warehouses in KG or configured bag packaging."
    />
  );
}
