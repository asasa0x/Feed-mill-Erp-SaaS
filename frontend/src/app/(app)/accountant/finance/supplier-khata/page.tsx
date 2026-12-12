"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PartyKhataView } from "@/components/khata/PartyKhataView";

function AccountantSupplierKhataInner() {
  const searchParams = useSearchParams();
  const partyId = searchParams.get("party_id");
  return <PartyKhataView partyType="supplier" portal="accountant" initialPartyId={partyId} />;
}

export default function AccountantSupplierKhataPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading Supplier Khata...</div>}>
      <AccountantSupplierKhataInner />
    </Suspense>
  );
}
