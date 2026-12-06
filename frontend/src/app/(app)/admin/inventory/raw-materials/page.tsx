"use client";

import React from "react";
import { ProductCatalogView } from "@/components/inventory/ProductCatalogView";

export default function RawMaterialsPage() {
  return (
    <ProductCatalogView
      productType="raw_material"
      title="Raw Materials"
      subtitle="Manage feed ingredients (e.g., Maize, Soybean Meal, Wheat, Canola, Premix) with configurable KG/bag packaging and reorder thresholds."
    />
  );
}
