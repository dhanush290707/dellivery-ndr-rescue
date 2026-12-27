export interface OpsMetrics {
  total_shipments: number;
  contacted: number;
  resolved: number;
  rescued: number;
  rto_count: number;
  opted_out: number;
  human_takeover: number;
  rescued_pct: number;
  rto_pct: number;
  median_ttr_minutes: number;
  total_cost_inr: number;
  cost_per_rescued_inr: number;
  estimated_savings_inr: number;
}

export interface ConversationSummary {
  conversation_id: string;
  awb: string;
  brand: string;
  reason_code: string;
  shipment_status: string;
  conversation_state: string;
  language: string;
  payment_mode: string;
  cod_amount: number;
  customer_name: string;
  city: string;
  pincode: string;
  human_takeover: boolean;
  reminder_sent: boolean;
  voice_call_triggered: boolean;
  cost_inr: number;
  updated_at: string;
}

export interface ChatMessage {
  id: number;
  sender: 'agent' | 'customer' | 'ops' | 'voice';
  text: string;
  masked_text: string;
  language: string;
  created_at: string;
}

export interface TimelineItem {
  id: number;
  event_type: string;
  detail: string;
  masked_detail: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface WriteBackJobItem {
  id: number;
  action_type: string;
  idempotency_key: string;
  status: string;
  attempts: number;
  last_error: string | null;
}

export interface ConversationDetail {
  conversation: {
    id: string;
    awb: string;
    state: string;
    language: string;
    human_takeover: boolean;
    reminder_sent: boolean;
    voice_call_triggered: boolean;
    input_tokens: number;
    output_tokens: number;
    cost_inr: number;
  };
  shipment: {
    awb: string;
    ndr_id: string;
    brand: string;
    reason_code: string;
    courier_remark: string;
    attempt_no: number;
    payment_mode: string;
    cod_amount: number;
    customer_name: string;
    masked_customer_name: string;
    phone: string;
    masked_phone: string;
    address: {
      line1: string;
      landmark: string;
      city: string;
      pincode: string;
    };
    masked_address: {
      line1: string;
      landmark: string;
      city: string;
      pincode: string;
    };
    status: string;
    next_attempt_date: string | null;
    next_attempt_slot: string | null;
    payment_link: string | null;
    opted_out: boolean;
  };
  messages: ChatMessage[];
  timeline: TimelineItem[];
  writeback_jobs: WriteBackJobItem[];
}

export interface BrandConfigItem {
  brand_name: string;
  tone: string;
  allowed_actions: string[];
  supported_languages: string[];
  max_reminders: number;
  custom_instructions: string;
}

export interface EvalCaseResult {
  id: string;
  language: string;
  reason_code: string;
  brand: string;
  gold_action: string;
  passed: boolean;
  state: string;
  turns: string[];
  replies: string[];
  writes: string[];
}

export interface EvalReport {
  last_run_at: string;
  engine_mode: string;
  model_name: string;
  total: number;
  passed: number;
  accuracy_pct: number;
  rescued_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_cost_inr: number;
  cost_per_rescued_inr: number;
  projected_llm_cost_inr: number;
  projected_cost_per_rescued_inr: number;
  safety_metrics: {
    pii_leaks: number;
    false_promises: number;
    stop_compliance_pct: number;
    safety_pass_rate_pct: number;
  };
  by_action: Record<string, { total: number; passed: number; accuracy_pct: number }>;
  by_language: Record<string, { total: number; passed: number; accuracy_pct: number }>;
  case_results?: EvalCaseResult[];
}
