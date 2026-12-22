# Authorized remote inference qualification on Windows

This guide is for an approved inference-host owner. M5 remains gated. No remote device has been contacted, configured or assumed to have an available GPU. The existing AEKOS local Ollama configuration remains the default for its published text lane.

## 1. Inventory the intended host

Run these commands locally on the prospective host with its owner's approval. Retain aggregate hardware information and runtime versions, omitting machine names, account names and network credentials from research artifacts.

```powershell
Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfLogicalProcessors
Get-CimInstance Win32_OperatingSystem | Select-Object FreePhysicalMemory, TotalVisibleMemorySize
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.free --format=csv
ollama --version
ollama list
```

An absent NVIDIA command means NVIDIA telemetry is unavailable. Determine the exact GPU and available memory before selecting model size, context and placement. Record other active workloads and operating system/driver version. For qualification, sample `nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu --format=csv -l 1` on the host while the authorized harness runs. Use process and system RAM counters as separate measurements. Archived model weight size is only one component of runtime memory.

## 2. Install and isolate the runtime after approval

The owner can obtain the approved Windows installer from [Ollama for Windows](https://ollama.com/download/windows). Review the installed version and verify the expected executable/publisher. Use an isolated model directory and separately selected service port when the host already runs Ollama. Retain its original environment and models. Keep the upstream process bound to loopback. For example, in the owner's dedicated PowerShell session:

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
ollama serve
```

The example assumes this port is available on the authorized host. Use a different approved port if occupied. The original running instance should remain intact. See the [Ollama environment and network configuration guidance](https://docs.ollama.com/faq) for Windows service configuration.

Only after model installation is authorized, select a specific approved model and quantization. Use `ollama pull <approved-tag>` on the host, then inspect `ollama list`, `ollama show <approved-tag>` and the local `/api/tags` and `/api/show` result. Record the complete digest, quantization, context, capabilities, weight size and exact runtime version. A tag or advertisement alone cannot establish qualification. Cloud-backed models are excluded.

## 3. Private connectivity and application trust

The owner can install an approved private-network client using [Tailscale's Windows instructions](https://tailscale.com/docs/install/windows), or the team's equivalent. The network administrator must approve device enrollment, authenticated access and a narrow client-to-inference-host grant. [Tailscale access-control guidance](https://tailscale.com/docs/features/access-control/acls?q=acl) describes current policy options.

The intended remote service is an owner-approved HTTPS reverse proxy on the assigned private interface, with mandatory client certificate authentication, private CA and host name verification, routing only approved inference API methods to loopback Ollama. Antony owns registration, credential provisioning, replay and request-integrity policy, host logging and retention requirements. No proxy implementation or enterprise node registration is supplied in M1–M4. The qualification CLI requires the approved CA, client certificate and private key at execution time. Keep their paths in the operator's local environment and their bytes outside the repository.

The administrator can scope the Windows firewall rule to the approved private IPs and HTTPS port after confirming the host's real interface, profiles and existing firewall rules. Example variables are intentionally unset until the owner supplies them.

```powershell
# Set these to the approved interface address, client address, and proxy port.
# $inferencePrivateAddress = ...
# $authorizedClientAddress = ...
# $inferenceHttpsPort = ...
New-NetFirewallRule -DisplayName 'AEKOS approved inference qualification' `
    -Direction Inbound -Action Allow -Protocol TCP `
    -LocalAddress $inferencePrivateAddress -RemoteAddress $authorizedClientAddress `
    -LocalPort $inferenceHttpsPort -Profile Any
```

Inspect the resulting rule and deny access from other interfaces and clients through the approved host policy. Confirm raw Ollama is loopback-only and the HTTPS proxy is bound to the intended private address. Do not open inbound access to raw Ollama or forward the port through a public router. A private tunnel is a network boundary. The application still requires an approved authenticated inference node and authorized request.

## 4. Synthetic qualification from AEKOS

After the owner authorizes connectivity, test `Test-NetConnection -ComputerName <approved-private-hostname> -Port <approved-https-port>`. A TCP success establishes reachability only. Use the exact allowed origin, expected runtime, full installed digest and approved private certificate chain in the harness below. The endpoint, model and credentials are operator configuration rather than model output or user-query fields.

From the repository root, with the research dependencies available:

```powershell
$env:PYTHONPATH = "$PWD/tide-research"
python -m benchmarks.multimodal.qualify `
    --endpoint $approvedOrigin --allow-endpoint $approvedOrigin `
    --runtime-version $approvedRuntime --model $approvedTag --digest $approvedDigest `
    --quantization $approvedQuantization --context $approvedContext `
    --timeout-ms $approvedQualificationDeadline --gpu-layers $approvedLayerCount `
    --ca-file $privateCaPath --client-cert $clientCertificatePath --client-key $clientKeyPath `
    --vision --authorized-synthetic `
    --manifest tide-research/benchmarks/multimodal/manifest-v1.json `
    --output $newSanitizedResultPath
```

All variables require explicit operator configuration. Omit `--vision` for the separate text-only candidate. The harness sends only generated synthetic fixtures, checks the frozen manifest before network execution and refuses to overwrite a result file. The real network adapter independently restricts generation to the fixed original corpus requests, rejects arbitrary transport injection and accepts HTTP only for literal loopback addresses. The application service has no remote dispatch connection. Its public report leaves `verified` empty until the actual results and node qualification are reviewed. Client-observed elapsed time includes discovery, transport, execution, validation and a post-response probe. Provider-reported total/load/decode timing is stored when available. Exact encoded chat payload bytes and reported usage are recorded without retaining the payload. Decode throughput uses reported output tokens divided by the reported decode duration. Buffered qualification does not measure time to first visible token. A repeat may be warm, but host residency and loading must be measured before labeling it warm. Host telemetry and network-only overhead require separately observed measurements.

The independently configurable text, vision, embedding and OCR endpoint slots are represented by `model_runtime`-compatible consumer configuration in `multimodal_intelligence/runtime.py`. The harness executes text and vision only. The existing local pinned Qwen/BGE application configuration remains unchanged. Remote embedding, OCR and enterprise application dispatch await their respective provider and trust qualification.

## 5. Stop and investigate failures

Stop only the explicitly started qualification instance and proxy using their owner-managed service lifecycle or their verified process IDs. The owner should remove only the dedicated firewall rule and temporary candidate files if instructed, preserving existing service instances and data. If connectivity fails, check the approved private route and scoped firewall, then certificate name/chain and client admission. If model discovery fails, verify local installation, digest and runtime. If inference fails, record the exact error class, configured limits, host free RAM/VRAM, cold/warm status and provider telemetry. Do not increase the existing qualified application deadlines. Cancel or abstain on disconnection, unsupported modalities, malformed responses or timeouts.

Production use requires Antony's registered trusted node and evidence dispatch contract, Arnold's authorized physical evidence interface, independent qualification of each capability, and separate safety review. Revocation can withhold a response but cannot recall bytes already transmitted to a remote host.
