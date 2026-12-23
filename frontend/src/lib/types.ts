export type Role = "analyst" | "senior_investigator" | "admin";

export type User = { user_id: number; username: string; name: string; role: Role; active: boolean };

export type Summary = {
  data_until: string | null;
  transactions: number;
  alerts: number;
  alerts_last_7_days: number;
  critical_alerts: number;
  rule_alerts: number;
  confirmed_frauds: number;
  model_version: string | null;
};

export const ROLE_LABEL: Record<Role, string> = {
  analyst: "Analyst",
  senior_investigator: "Senior investigator",
  admin: "Admin",
};

export type Band = "low" | "medium" | "high" | "critical";
export type CaseStatus = "open" | "escalated" | "confirmed" | "dismissed";
export type DecisionKind = "confirm" | "dismiss" | "escalate";

export type Reason = { code: string; text: string; source: "network" | "model" | "pattern"; feature: string; value: number; impact: number };
export type Score = {
  risk_score: number; band: Band; behavior_score: number; graph_score: number; model_score: number;
  is_alert: boolean; model_version: string; reasons: Reason[];
};
export type Txn = {
  txn_id: string; ts: string; customer_id: string; account_id: string; channel: string; amount: number;
  merchant_id: string | null; merchant_category: string | null; recipient_account: string | null;
  device_id: string | null; ip_address: string | null; city: string | null; country: string | null;
  status: string; score: Score | null; rule_hits: string[];
};
export type TxnPage = { total: number; limit: number; offset: number; items: Txn[] };

export type CaseSummary = {
  case_id: number; customer_id: string; customer_name: string | null; city: string | null; status: CaseStatus;
  priority: number; max_risk: number; n_alerts: number; total_amount: number; first_alert_ts: string;
  last_alert_ts: string; created_at: string; top_reasons: string[];
  ring_id: number | null; ring_size: number; // linked to other customers' cases by a shared device or IP
};
export type CasePage = { total: number; items: CaseSummary[] };
export type DecisionRecord = { decision_id: number; decision: DecisionKind; note: string; by: string; role: string; created_at: string };
export type LinkedEntity = {
  entity_type: "account" | "device" | "ip"; entity_id: string; confirmed_fraud: boolean;
  hops_to_fraud: number | null; linked_accounts: number | null; community_accounts: number | null;
};
export type RingCase = { case_id: number; customer_id: string; customer_name: string | null; status: CaseStatus; priority: number; shared: string[] };
export type CaseDetail = CaseSummary & { decided_at: string | null; alerts: Txn[]; decisions: DecisionRecord[]; linked: LinkedEntity[]; ring: RingCase[] };
export type CaseStats = {
  open: number; escalated: number; confirmed: number; dismissed: number; active_critical: number;
  avg_minutes_to_decision: number | null; analyst_agreement: number | null;
};

export type Profile = {
  transactions: number; first_seen: string; last_seen: string; txns_per_week: number; max_amount: number;
  typical_amount: Record<string, number>; usual_range: Record<string, [number, number]>;
  channels: Record<string, number>; hours: number[]; cities: Record<string, number>; countries: Record<string, number>;
  devices: { device_id: string; first_seen: string; linked_accounts: number; flagged: boolean }[];
  ips: { ip_address: string; first_seen: string; linked_accounts: number; flagged: boolean }[];
  known_payees: number; known_merchants: number;
};
export type Customer = {
  customer_id: string; name: string; age: number; segment: string; city: string; state: string;
  monthly_income: number | null; phone: string | null; pii_masked: boolean; // analysts see these masked
  account_id: string; account_type: string; account_opened: string; credit_limit: number; alerts: number;
  highest_risk: number | null; profile: Profile | null;
};

export type GraphNode = {
  id: string; type: "account" | "device" | "ip"; label: string; focus: boolean; confirmed_fraud: boolean;
  hops_to_fraud: number | null; alerts: number; customer_id: string | null;
};
export type GraphEdge = { source: string; target: string; kind: "USED_DEVICE" | "USED_IP" | "PAID"; count: number; amount: number | null };
export type Graph = { nodes: GraphNode[]; edges: GraphEdge[]; truncated: boolean };

type Side = { alerts: number; fraud_caught: number; false_alerts: number; precision: number; recall: number; false_positive_rate: number; precision_at_k: Record<string, number> };
export type Evaluation = {
  transactions: number; fraud: number; trace: Side; rules: Side; test_from: string; test_to: string; model_version: string;
  scenarios: Record<string, { transactions: number; trace_recall: number; rules_recall: number }>;
};

export type CaseReport = {
  report: {
    summary: string; likely_pattern: string; evidence: { text: string; txn_ids: string[]; sources: string[] }[];
    innocent_explanations: string[]; next_steps: string[]; recommendation: DecisionKind; confidence: "low" | "medium" | "high";
    tools_used?: string[];
  };
  model: string;
  created_at: string;
};

export type NewCases = { last_id: number; items: CaseSummary[] };

export type LinkedAccount = {
  account_id: string; customer_id: string | null; customer_name: string | null; city: string | null;
  relation: "used" | "owner" | "paid" | "paid_by"; txns: number; amount: number | null;
  first_ts: string | null; last_ts: string | null; alerts: number; confirmed_fraud: boolean;
};
export type EntityLinks = {
  entity_type: "account" | "device" | "ip"; entity_id: string; confirmed_fraud: boolean; hops_to_fraud: number | null;
  community_accounts: number | null; community_confirmed: number | null; total: number; accounts: LinkedAccount[];
};

export type FeedItem = Txn & { customer_name: string | null };
export type CustomerRow = {
  customer_id: string; name: string; age: number; segment: string; city: string;
  alerts: number; highest_risk: number | null; open_cases: number;
};
export type CustomerList = { total: number; items: CustomerRow[] };
export type AuditRow = {
  audit_id: number; ts: string; who: string | null; role: Role | null; action: string;
  object_type: string | null; object_id: string | null; details: Record<string, string | number | boolean | null>;
};
export type AuditPage = { total: number; items: AuditRow[] };

export type PatternStatus = "pending" | "approved" | "rejected";
type Count = { value: string; payments: number };
export type PatternFacts = {
  payments: number; customers: number; total_amount: number; median_amount: number; first_seen: string; last_seen: string;
  shared_reasons: { text: string; payments: number }[]; channels: Count[]; countries: Count[]; merchant_categories: Count[];
  average_risk: number; average_model_score: number; examples: string[];
};
export type Pattern = {
  pattern_id: number; status: PatternStatus; title: string; description: string; facts: PatternFacts; created_at: string;
  decided_at: string | null; decided_by: string | null; note: string; new_matches: number;
};
export type PatternDetail = Pattern & { payments: Txn[] };

export type RuleRow = { rule_id: string; name: string; description: string; hits: number; confirmed_fraud: number; also_trace_alert: number; precision: number | null };
export type GapTxn = Txn & { case_id: number | null };
export type GapSide = { total: number; amount: number; examples: GapTxn[] };
type ExamPart = { transactions: number; amount: number };
export type RulesGap = {
  confirmed_fraud: number; both: number; neither: number; trace_only: GapSide; rules_only: GapSide; rules: RuleRow[];
  exam: {
    test_from: string; test_to: string; transactions: number; fraud: number;
    overlap: Record<"both" | "trace_only" | "rules_only" | "missed_by_both", ExamPart>;
    scenarios: Record<string, { transactions: number; trace_recall: number; rules_recall: number }>;
  } | null;
};

export type ThresholdRow = { threshold: number; alerts: number; fraud_caught: number; false_alerts: number; precision: number | null; share_of_fraud_caught: number | null };
export type TrainingRun = {
  run_id: number; status: "queued" | "running" | "done" | "failed"; reason: string; requested_by: string | null; requested_at: string;
  started_at: string | null; finished_at: string | null; version: string | null; message: string;
};
export type AdminSettings = {
  alert_threshold: number; min_threshold: number; max_threshold: number; retrain_schedule: "off" | "weekly"; model_version: string | null;
  threshold_table: { since: string | null; confirmed_fraud: number; rows: ThresholdRow[] }; runs: TrainingRun[];
};
