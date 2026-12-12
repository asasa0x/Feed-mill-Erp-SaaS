"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PartyKhataView } from "@/components/khata/PartyKhataView";

function AdminSupplierKhataInner() {
  const searchParams = useSearchParams();
  const partyId = searchParams.get("party_id");
  return <PartyKhataView partyType="supplier" portal="admin" initialPartyId={partyId} />;
}

export default function AdminSupplierKhataPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading Supplier Khata...</div>}>
      <AdminSupplierKhataInner />
    </Suspense>
  );
}
