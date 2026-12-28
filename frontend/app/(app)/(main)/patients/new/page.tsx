"use client";
import { useRouter } from "next/navigation";
import { PatientForm } from "@/components/patient-form";
import { useToast } from "@/components/ui";

export default function NewPatient() {
  const router = useRouter();
  const toast = useToast();
  return (
    <div className="page narrow">
      <title>Register a patient | GP-AI</title>
      <h1>Register a patient</h1>
      <PatientForm onCancel={() => router.back()} onSaved={(p) => { toast(`Registered as ${p.local_id}.`); router.replace(`/patients/${p.id}`); }} />
    </div>
  );
}
