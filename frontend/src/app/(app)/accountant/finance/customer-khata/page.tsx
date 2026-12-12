"use client";

import React, { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PartyKhataView } from "@/components/khata/PartyKhataView";

function AccountantCustomerKhataInner() {
  const searchParams = useSearchParams();
  const partyId = searchParams.get("party_id");
  return <PartyKhataView partyType="customer" portal="accountant" initialPartyId={partyId} />;
}

export default function AccountantCustomerKhataPage() {
  return (
    <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading Customer Khata...</div>}>
      <AccountantCustomerKhataInner />
    </Suspense>
  );
}
