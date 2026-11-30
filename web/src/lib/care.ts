export interface CareConsent {
  email: boolean; whatsapp: boolean; cab: boolean; loan: boolean; reminders: boolean;
  reminder_channel: "email" | "whatsapp"; cab_partner: string; loan_partner: string; pickup: string;
  contact_allowed: boolean; email_updates_enabled: boolean; version: number;
}
export interface CareOptions {
  email_ready: boolean; whatsapp_ready: boolean; timezone: string; reminder_hours: number[];
  cab_partner: { name: string; key: string; ready: boolean };
  loan_partner: { name: string; key: string; ready: boolean };
}
export interface CareJob {
  id: string; action: string; channel: string; state: string; provider_id: string | null;
  scheduled_at: string | null; due_at: string; updated_at: string; last_error: string;
  result: { driver_name?: string; driver_phone?: string; vehicle?: string; plate?: string; pickup_at?: string; fare_inr?: number };
  materials: { lines?: string[]; links?: { label: string; url: string }[] };
}
export interface CareSummary { consent: CareConsent; options: CareOptions; jobs: CareJob[] }

export const careState: Record<string, string> = {
  queued: "Queued", processing: "Submitting to provider", blocked: "Needs provider configuration",
  accepted: "Accepted by provider; awaiting final outcome", confirmed: "Booking confirmed by partner",
  delivered: "Delivery reported by provider", read: "Read reported by provider", completed: "Partner reports completion",
  failed: "Failed", cancelled: "Cancelled", expired: "Action window passed", unknown: "Outcome unknown; check provider reference",
};
