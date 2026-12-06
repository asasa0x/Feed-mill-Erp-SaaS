"use client";

import React from "react";
import { StockMovementView } from "@/components/inventory/StockMovementView";

export default function StockOutPage() {
  return (
    <StockMovementView
      mode="stock_out"
      title="Stock Out (Issues)"
      subtitle="Issue stock from authorized warehouses with backend transactional availability checks and negative-stock protection."
    />
  );
}
