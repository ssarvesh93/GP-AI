import { UserPlus } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { PatientSearch } from "@/components/patient-search";

export const metadata: Metadata = { title: "Patients" };

export default function Patients() {
  return (
    <div className="page">
      <div className="row between"><h1>Patients</h1><Link href="/patients/new" className="btn primary"><UserPlus size={18} aria-hidden />Register a patient</Link></div>
      <PatientSearch label="Find a patient" browse />
    </div>
  );
}
