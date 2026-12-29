import { SelectField } from "./ui";

const STATES = ["Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh", "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh",
  "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
  "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"];

/** A list, so that one state is always spelled in one way and can be counted. */
export function StateField({ label = "State", value, onValue }: { label?: string; value: string; onValue: (v: string) => void }) {
  const other = value && !STATES.includes(value) ? [value] : [];
  return <SelectField label={label} value={value} onValue={onValue} options={[["", "Not recorded"], ...[...other, ...STATES].map((s) => [s, s] as const), ...(value === "Outside India" ? [] : [["Outside India", "Outside India"] as const])]} />;
}
