"use client";

import React from "react";
import { ProductCatalogView } from "@/components/inventory/ProductCatalogView";

export default function FinishedProductsPage() {
  return (
    <ProductCatalogView
      productType="finished_product"
      title="Finished Feed Products"
      subtitle="Manage finished poultry, cattle, and aqua feed SKUs with multi-size bag packaging (e.g., 25 KG, 40 KG, 50 KG) and stock thresholds."
    />
  );
}
