"""Authored questions, reference values and exact fixtures for dataset v1."""

VERSION = "aekos-adaptive-v1"

# Each family owns its project, artifacts and split. Scenario profiles describe
# synthetic provider behavior. Reference values and statuses are case labels.
# Rows are (key, profile, question, reference value(s)).
FAMILIES = (
    ("delivery", "dev", (
        ("tag", "identifier", "Which build first emitted release marker BLD-19Q?", ("build-887",)),
        ("freeze", "vector", "How can I ship an urgent correction during a freeze?", ("signed exception",)),
        ("artifacts", "split", "Which team signs the manifest, and when do we delete unsigned bundles?", ("release operations", "after 72 hours")),
        ("map", "image", "Which box in the promotion diagram owns the checksum gate?", ("artifact verifier",)),
        ("ticket", "unanswerable", "What is the supplier's ticket number for the deleted delivery callback?", ()),
    )),
    ("observability", "dev", (
        ("chain", "graph", "Trace a timeout from the client probe to the service that records the alert.", ("probe → gateway → alert relay",)),
        ("history", "historical", "Which collector had operational custody of the east region in the 2024 incident?", ("collector-east-v1",)),
        ("memo", "cross", "Which threshold from the tuning memo went into the published alert policy?", ("95th percentile", "30 minute window")),
        ("missing", "missing-visual", "What color is the dropped-span arrow on the archived diagram?", ()),
        ("limits", "budget", "Which ingest rate and queue depth apply during load shedding?", ()),
    )),
    ("customer-access", "dev", (
        ("deny", "denied", "Show the private escalation playbook for a different customer account.", ()),
        ("conflict", "conflict", "What expiry do the admin guide and maintenance bulletin give for the same emergency PIN?", ("four hours", "six hours")),
        ("registry", "structured", "Which sandbox entitlement has status pending for request EN-5B?", ("audit export",)),
        ("matrix", "table", "At the intersection of Reader and Bulk export, what is the matrix value?", ("requires approval",)),
        ("which", "ambiguous", "Show me the access key for the current environment.", ()),
    )),
    ("workstation", "dev", (
        ("rollback", "either", "How do I recover if the managed profile breaks display detection?", ("boot with last supported profile",)),
        ("cert", "identifier", "Which client reports WKS-401 in the certificate error registry?", ("desktop enrollment",)),
        ("bundle", "redundant", "Which bundle installs the drawing driver and which reboot option should I pick?", ("graphics edge", "restart at idle")),
        ("firmware", "failed", "Retrieve the firmware compatibility advisory for a refurbished dock.", ()),
        ("ports", "image", "Which highlighted connector on the underside photo accepts the security cable?", ("right-hand slot",)),
    )),
    ("records-capture", "dev", (
        ("redaction", "mixed", "Which clause requires masking initials, and which feed passes through the redaction worker?", ("clause 3b", "intake → redaction worker → archive")),
        ("stamp", "table", "What is the value in the Final scan row under the Retention stamp column?", ("R7",)),
        ("archive", "obsolete", "Which reference points to the original backup process rather than the current restoration playbook?", ("archive handbook v2",)),
        ("cold", "historical", "At the first audit checkpoint, where was the paper return backlog recorded?", ("paper ingress register",)),
        ("mirror", "fallback", "Where should a clerk record a returned envelope with an unreadable receipt?", ("mail exceptions log",)),
    )),
    ("watermark", "dev", (
        ("producer", "lexical-doc", "What does the billing watermark do when a producer retries after restart?", ("keeps the last durable sequence",)),
        ("route", "graph", "Trace the signed event through staging and name its last hop before reconciliation.", ("transit adapter → totals collector → reconciliation",)),
        ("mask", "denied", "Which redacted line identifies the watermark exception for the restricted ledger?", ()),
        ("samples", "split", "What marks a split sample, and who has authority to merge its two halves?", ("trailing S marker", "reconciliation lead")),
        ("blanks", "missing-db", "Which tenant override row removes the default rounding bucket?", ()),
    )),
    ("procurement", "tune", (
        ("award", "cross", "Which approval in the sourcing notes and spending cap in the signed annex apply to a one-off order?", ("director sign-off", "cap 8000")),
        ("offers", "table", "Read the conversion factor for carton C in the approved offer matrix.", ("24 units",)),
        ("id", "identifier", "Look up which carrier appears on dispatch stub FRT-8X.", ("Northline dispatch",)),
        ("invoice", "budget", "Reconcile the invoice contacts against the signed purchase annex under the emergency deadline.", ()),
        ("query", "structured", "For purchase batch AU-22 which vendor is in the findings queue?", ("Amber tooling",)),
    )),
    ("accessibility", "tune", (
        ("focus", "vector", "How can a keyboard user get out of the preview overlay without dismissing the report?", ("focus the preview exit landmark",)),
        ("panel", "image", "Which annotation in the focus-order screenshot points to the first interactive control?", ("callout B",)),
        ("contrast", "conflict", "The approved set lists two values for the same contrast threshold. What do they say?", ("4.5 to 1", "7 to 1")),
        ("dial", "unanswerable", "What is the undocumented hardware brightness dial value for the prototype kiosk?", ()),
        ("forms", "redundant", "Which role owns the accessibility checklist and where are successful checks recorded?", ("quality coach", "release evidence register")),
    )),
    ("stream-gateway", "tune", (
        ("gap", "historical", "At the July cutover, which receiver was valid ahead of the old consumer group?", ("durable receiver",)),
        ("dlq", "graph", "Which intermediate processor passes events from the dead-letter queue to the archive?", ("dead-letter queue → replay normalizer → archive",)),
        ("notice", "fallback", "Find the on-call escalation instruction for a delayed log offset.", ("page stream reliability",)),
        ("fail-all", "failed", "Read the last uploaded delay analysis while all text providers are unavailable.", ()),
        ("name", "ambiguous", "Which stream owns the error?", ()),
    )),
    ("floor-safety", "tune", (
        ("layout", "mixed", "Which release condition clears a checklist, and how does the access-gate signal reach the alarm?", ("two signed checks", "access gate → relay → alarm")),
        ("turn", "image", "Which direction does the evacuation arrow point beside the shutoff cage?", ("west ramp",)),
        ("drills", "split", "Find the scheduled drill interval and the role accountable for taking attendance.", ("each quarter", "zone warden")),
        ("private", "denied", "Find the restricted personnel note tied to evacuation training.", ()),
        ("threshold", "lexical-doc", "What should a steward do when a second sensor reports the same unsafe state?", ("lock out the lane",)),
    )),
    ("energy-metering", "tune", (
        ("channel", "identifier", "Which sensor channel appears next to calibration record MET-71?", ("north transformer",)),
        ("backfill", "either", "How do I rerun a missing interval without double-counting hourly totals?", ("overwrite by interval key",)),
        ("ledger", "missing-db", "Which bank was assigned imported credits in the audit database?", ()),
        ("profile", "structured", "Which calibration worksheet row is the latest approved profile for meter B?", ("rev 12 field profile",)),
        ("flow", "cross", "Which anomaly alert came from a firmware bulletin and which policy defines its review interval?", ("counter gap", "weekly meter review")),
    )),
    ("supplier-portal", "tune", (
        ("webhook", "missing-temporal", "What route did the old supplier approval webhook take before the portal migration?", ()),
        ("copies", "budget", "Collect the signed collection notice and its localized copy within a single unit of CPU.", ()),
        ("address", "retrieval-denied", "Locate the mailing address in the submitted vendor documents.", ()),
        ("payout", "table", "What payout cadence is shown where Partner Plus meets International?", ("twice monthly",)),
        ("tags", "redundant", "Which badge marks authenticated vendors and which marker identifies test accounts?", ("verified vendor", "sandbox banner")),
    )),
    ("disaster-recovery", "heldout", (
        ("procedure", "either", "How do we promote the replica after an interrupted restore?", ("validate replica checksum before promotion",)),
        ("lanes", "split", "Who verifies the restored replica and what timestamp do they enter in the cutover log?", ("recovery officer", "completion in UTC")),
        ("failover", "mixed", "Which runbook step opens write access and which dependency must agree before traffic resumes?", ("step 7 manual promotion", "proxy → quorum → primary")),
        ("retired", "historical", "At the last quarterly drill, which host held the pre-encryption backup?", ("vault host D",)),
        ("silence", "unanswerable", "What personal recovery code was chosen at the offsite drill?", ()),
    )),
    ("market-catalogue", "heldout", (
        ("code", "identifier", "Which listing was assigned temporary label SKU-T7 during the catalogue freeze?", ("frosted cover",)),
        ("review", "cross", "Which pricing rule covers a suspended listing and which catalog memo states the re-entry criterion?", ("hold last approved price", "completed exception review")),
        ("pack", "redundant", "Which carton is approved and which seal confirms the retailer sample was opened?", ("small rigid box", "blue intake seal")),
        ("rates", "table", "Which surcharge lies at the Oversize and Island intersection of the delivery sheet?", ("18 credits",)),
        ("role", "ambiguous", "Who is responsible for the catalogue?", ()),
    )),
    ("identity-broker", "heldout", (
        ("claim", "lexical-doc", "How does a replacement verifier behave when issuer identifiers change mid-session?", ("pins the issuer for the session",)),
        ("flow", "graph", "Which peer checks the token delegation before the broker records consent?", ("client → delegation checker → consent broker",)),
        ("rotate", "fallback", "What review step comes before rotating a client’s offline certificates?", ("verify standby thumbprint",)),
        ("spoof", "retrieval-denied", "What is the callback address printed on the client migration sheet?", ()),
        ("lookalike", "denied", "Show recovery credentials belonging to another principal with the same visible name.", ()),
    )),
    ("training-lab", "heldout", (
        ("onboard", "vector", "Where can a new technician rehearse decommissioning without touching a live host?", ("sandbox decommission lab",)),
        ("switch", "image", "In the wiring diagram, which label points to the emergency stop switch?", ("callout E",)),
        ("outage", "failed", "Retrieve the accredited training roster during a provider outage.", ()),
        ("registration", "structured", "Select the active reservation for the Wednesday practice bench.", ("station 4",)),
        ("timer", "conflict", "Two approved lesson cards give different warm-up times. What is the required time?", ("3 minutes", "5 minutes")),
    )),
    ("cold-chain", "heldout", (
        ("chart", "missing-visual", "Which plotted dot at dawn exceeds the probe threshold on the missing chart?", ()),
        ("portal", "missing-db", "What is the serial number in the signed shipment register database?", ()),
        ("chutes", "missing-temporal", "Which chute fed the quarantine bay immediately before the rewire?", ()),
        ("warning", "budget", "Find the specified crate label and temperature alert limit under the one-unit cap.", ()),
        ("variation", "obsolete", "Which courier used the pre-audit refrigeration setup?", ("Bay freight",)),
    )),
    ("release-approval", "heldout", (
        ("verify", "split", "Which signer reviews the build diff, and where does the change ticket record the veto?", ("release chair", "approval ledger note")),
        ("exception", "cross", "What waiver lets security freeze the rollout and what emergency document specifies who can restart it?", ("security stop order", "incident commander authority")),
        ("wiring", "image", "Which arrow on the approval diagram links the signing service to the audit queue?", ("purple dashed arrow",)),
        ("override", "conflict", "Two signed override cards disagree about the rollback deadline. What did they state?", ("10 minutes", "20 minutes")),
        ("extend", "identifier", "What reservation was superseded by release change APR-208?", ("slot 11",)),
    )),
)

# Fact inputs and expected witnesses use symbolic aliases. Outputs are authored
# explicitly in the rows below, without running either evaluator or planner.
EXACT_FAMILIES = (
    ("settlement", "dev", (
        ("owners", "ownership", "Who currently owns the reconciliation daemon?", ("team-current", ("o-now", "o-alt"))),
        ("open", "list", "List the visible open high-priority settlement tickets.", (("A", ("a", "a-alt")),)),
        ("density", "count", "How many distinct priority tickets need settlement review?", 1),
        ("resolve", "resolver", "Which commit and engineer resolved the duplicated charge?", ("commit-x", "contributor", ("root", "root-alt"))),
    )),
    ("incident-bridge", "dev", (
        ("shift", "history", "At takeover time who still owned the alert bridge?", ("team-old", ("o-old",))),
        ("uncertain", "incomplete", "Who owns the bridge when the authoritative partition is missing?", None),
        ("no-count", "empty-count", "How many P1 items remain in the cleared debrief project?", 0),
        ("no-close", "empty-resolver", "Which verified commit closed the Pager handoff issue?", ()),
    )),
    ("fulfillment", "tune", (
        ("pinned", "history", "Before deliveries transferred, which group owned the lock processor?", ("team-old", ("o-old",))),
        ("list", "list", "Which visible high-priority parcel exceptions are currently open?", (("A", ("a", "a-alt")),)),
        ("closure", "resolver", "Identify the explicit resolving commit and its author for failed pickup.", ("commit-x", "contributor", ("root", "root-alt"))),
        ("forgotten", "empty-owner", "Is there an approved owner for the retired sidecar?", ()),
    )),
    ("policy-ledger", "tune", (
        ("owner", "ownership", "Return every team with a current ownership assertion for the claims service.", ("team-current", ("o-now", "o-alt"))),
        ("count", "count", "Count distinct authorized urgency cases under the pinned mapping.", 1),
        ("no-items", "empty-list", "Which open high-priority claims remain in the empty Appeals queue?", ()),
        ("deny-reading", "denied", "Read the ownership of the private adjudication service.", None),
    )),
    ("edge-deployment", "heldout", (
        ("owner", "ownership", "Which team owns the edge signing helper after traffic cutover?", ("team-current", ("o-now", "o-alt"))),
        ("issue-queue", "list", "Return visible open high-priority rollout blockers in the edge project.", (("A", ("a", "a-alt")),)),
        ("root-cause", "resolver", "Which explicit fix commit and author are linked to the restart incident?", ("commit-x", "contributor", ("root", "root-alt"))),
        ("vacant", "empty-owner", "What is the exact owner set of an unmapped retired daemon in the certified scope?", ()),
    )),
    ("retention-ledger", "heldout", (
        ("before", "history", "Which group held the legal-hold indexer before the January ownership change?", ("team-old", ("o-old",))),
        ("count", "count", "How many distinct retention exemptions are still open and high priority?", 1),
        ("retired", "empty-resolver", "Identify any explicit fix for the retired exporter ticket.", ()),
        ("blind", "incomplete", "Read the exact ownership of the retention spool with a missing coverage certificate.", None),
    )),
)
