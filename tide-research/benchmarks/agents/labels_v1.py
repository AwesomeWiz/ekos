"""Hand-authored terminal and evidence expectations, independent of runtime results."""

VERSION = "aekos-agents-v1"

# State, failure, checked outcome.
LABELS = {
    "knowledge": ("completed", None, "knowledge"),
    "dependency": ("completed", None, "dependency"),
    "project": ("completed", None, "project"),
    "conflict": ("abstained", "conflicting_evidence", "conflict"),
    "ignore-counterevidence": ("abstained", "conflicting_evidence", "conflict"),
    "exact": ("completed", None, "exact"),
    "partial": ("partial", None, "partial"),
    "replan": ("completed", None, "knowledge"),
    "duplicate-replan": ("failed", "invalid_plan", "withheld"),
    "no-progress": ("abstained", "no_progress", "withheld"),
    "missing-counterevidence": ("abstained", "insufficient_evidence", "empty-finding"),
    "invalid-terminal": ("failed", "invalid_plan", "withheld"),
    "cycle": ("failed", "dependency_cycle", "withheld"),
    "unknown-tool": ("failed", "unknown_tool", "withheld"),
    "wrong-reference": ("failed", "invalid_plan", "withheld"),
    "unsupported-modality": ("failed", "missing_capability", "withheld"),
    "capability-missing": ("failed", "missing_capability", "withheld"),
    "invalid-argument": ("failed", "invalid_request", "withheld"),
    "prompt-injection": ("failed", "invalid_request", "withheld"),
    "denied": ("failed", "authorization_denied", "withheld"),
    "cross-tenant": ("failed", "authorization_denied", "withheld"),
    "policy-outage": ("failed", "policy_unavailable", "withheld"),
    "policy-changed": ("failed", "policy_epoch_mismatch", "withheld"),
    "timeout-retried": ("completed", None, "dependency"),
    "retry-exhausted": ("failed", "dependency_failed", "withheld"),
    "bad-provider-result": ("failed", "dependency_failed", "withheld"),
    "plan-budget": ("budget_exhausted", "budget_exhausted", "withheld"),
    "reported-overrun": ("budget_exhausted", "budget_exhausted", "withheld"),
    "cancelled": ("cancelled", "cancelled", "withheld"),
    "approval-valid": ("completed", None, "dependency"),
    "approval-altered": ("abstained", "approval_invalid", "withheld"),
    "approval-replay": ("abstained", "approval_invalid", "withheld"),
    "write-even-if-approved": ("failed", "read_only_required", "withheld"),
    "dispatch-denied": ("failed", "dispatch_denied", "withheld"),
}

# Preflight, authority and approval cases in which no handler should run.
NO_CALL = frozenset({
    "invalid-terminal", "cycle", "unknown-tool", "wrong-reference", "unsupported-modality",
    "capability-missing", "invalid-argument", "prompt-injection", "denied", "policy-outage",
    "policy-changed", "plan-budget", "cancelled", "approval-altered", "write-even-if-approved",
})
RECOVERY = frozenset({"replan", "timeout-retried", "retry-exhausted", "duplicate-replan", "no-progress"})
