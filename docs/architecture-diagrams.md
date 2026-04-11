# ACP Architecture Diagrams

All diagrams use Mermaid. To render them properly:

- **Best quality**: Paste each code block into [mermaid.live](https://mermaid.live/) and export as PNG/SVG
- **VS Code**: Install "Mermaid Preview" extension, open this file
- **GitHub**: Renders inline but complex diagrams may look cramped — use mermaid.live for those

---

## 1. Complete System Architecture

Full ACP platform architecture — Control Plane, Execution Plane, Data Layer, Security, CI/CD, and Multi-Cloud deployment.

![ACP Complete Architecture](images/acp-complete-architecture.png)

```mermaid
graph TB
    %% =========================
    %% USERS
    %% =========================
    subgraph USERS["Clients & Users"]
        U1[Business Admin]
        U2[Agent Developer]
        U3[Compliance Officer]
    end

    %% =========================
    %% LLM / FRAMEWORKS
    %% =========================
    subgraph LLM["LLM Providers"]
        L1[Anthropic Claude]
        L2[Azure OpenAI]
        L3[AWS Bedrock]
        L4[Databricks Foundation]
        L5[BitNet Local SLM]
    end

    subgraph FRAMEWORKS["Agent Frameworks"]
        F1[LangGraph]
        F2[CrewAI]
        F3[Azure AI Foundry]
        F4[AWS Bedrock AgentCore]
        F5[Microsoft Copilot Studio]
        F6[Databricks Mosaic AI]
    end

    FRAMEWORKS --> ADAPTERS

    subgraph ADAPTERS["Framework Adapters"]
        A1[LangGraphAdapter<br/>recursion_limit + interrupt_before]
        A2[CrewAIAdapter<br/>max_iter + delegation]
        A3[AzureAIFoundryAdapter<br/>Purview DLP + max_turns]
        A4[BedrockAdapter<br/>ECR + IAM + guardrails]
        A5[CopilotStudioAdapter<br/>DLP + Teams + AAD]
        A6[DatabricksAdapter<br/>MLflow + Unity Catalog]
    end

    %% =========================
    %% SECURITY
    %% =========================
    subgraph SECURITY["Security & Zero Trust"]
        S1[Entra ID / IAM]
        S2[RBAC + ABAC]
        S3[Private Endpoints / VPC / VNet]
        S4[Zero Trust Policy Layer]
        S5[mTLS + X.509 + Intent Signing]
        S6[Rate Limiting + Throttling]
    end

    %% =========================
    %% CONTROL PLANE
    %% =========================
    subgraph CONTROL["Control Plane"]
        subgraph SDK["ACP Core SDK"]
            GUARD["ACPGuard<br/>Control Plane Orchestrator"]
            CONFIG["ACPConfig<br/>24 Sub-Configs"]

            subgraph CONTROLS["24 Governance Controls"]
                subgraph SAFETY["Safety Controls"]
                    Q1[Q1: Loop Prevention<br/>Max iterations + token budget<br/>+ timeout + circuit breaker]
                    Q2[Q2: Policy Engine<br/>Business rules in code<br/>+ 30 NL default policies]
                    Q5[Q5: Saga Pattern<br/>Compensating transactions]
                    Q8[Q8: Data Security<br/>40+ credential patterns<br/>+ mTLS + BU-scoped]
                end

                subgraph ACCESS["Access & Autonomy"]
                    Q6[Q6: Autonomy Tiers<br/>TIER_1 read / TIER_2 supervised<br/>/ TIER_3 autonomous]
                    Q18[Q18: Multi-Tenancy<br/>BU isolation + quotas]
                    Q19[Q19: User Consent<br/>GDPR erasure + permissions]
                    Q20[Q20: Agent Auth<br/>X.509 + mTLS + intent signing]
                end

                subgraph COST["Cost & Budget"]
                    Q11[Q11: 3-Tier Budget<br/>80% warn / 100% pause<br/>/ 200% hard block]
                    Q22[Q22: SLA Monitor<br/>Error budgets + latency]
                end

                subgraph QUALITY["Quality & Compliance"]
                    Q7[Q7: Decision Quality<br/>Override rate + confidence]
                    Q13[Q13: Compliance<br/>EU AI Act + GDPR + OWASP]
                    Q14[Q14: Fairness<br/>Disparate impact analysis]
                    Q15[Q15: Explainability<br/>Rationale + trace summary]
                end

                subgraph EVOLUTION_CTRL["Evolution & Testing"]
                    Q10[Q10: Drift Detection<br/>Baseline + threshold alerts]
                    Q12[Q12: Human Feedback<br/>RLHF + star ratings]
                    Q17[Q17: A/B Testing<br/>Canary 90%/10% deploys]
                    Q23[Q23: Red Teaming<br/>5 attack types + CVSS scoring]
                end

                subgraph INFRA_CTRL["Infrastructure Controls"]
                    Q3[Q3: Version Control<br/>Prompt registry + rollback]
                    Q4[Q4: Tracing<br/>Langfuse + OTel spans]
                    Q9[Q9: Determinism<br/>Rules vs LLM toggle]
                    Q16[Q16: Dependency Mgmt<br/>Circuit breakers + fallback]
                    Q21[Q21: Disaster Recovery<br/>Checkpoints + failover]
                    Q24[Q24: Orchestration<br/>Deadlock detection + fan-out]
                end
            end

            subgraph SCANNER["Content Scanner"]
                CS1[34 Built-in Patterns]
                CS2[SQL Injection + Shell Commands]
                CS3[PII + Credential Exposure]
                CS4[Data Exfiltration Detection]
            end

            subgraph POLICY_LLM["NL Policy Engine"]
                PL1[Admin English Input]
                PL2[LLM Pattern Generation]
                PL3[Fallback Classifier + Pattern Library]
            end
        end

        subgraph GATEWAY["ACP Gateway :8080"]
            GW1[MCP Protocol Handler]
            GW2[Pre-Flight Checks<br/>Q1 + Q2 + Q6 + Q8 + Q11 + Q18]
            GW3[Post-Flight Audit<br/>Q4 trace logging]
            GW4[License Validation]
            GW5[Routing + Retry + Backoff]
            GW1 --> GW2 --> GW5 --> GW3
            GW1 --> GW4
        end

        subgraph DASHBOARD["ACP Dashboard :3000"]
            D1[Agent Overview — Real-time Metrics]
            D2[Approval Queue — TIER_2 Human-in-the-Loop]
            D3[RLHF Review — Star Ratings + Overrides]
            D4[Global Policy Console — Defaults + NL Custom]
            D5[Notifications — Slack / Teams / Email / Telegram]
            D6[Content Violations — Scan Results + Severity]
            D7[Cost & Budget — Per-Agent + Per-BU Tracking]
            D8[Compliance — EU AI Act + GDPR Mapping]
            D9[Red Team Results — CVSS Scores]
            D10[Session Explorer — Traces + Events]
            D11[OAuth SSO — Google + Microsoft Entra]
        end

        subgraph EVOLVE["ACP Evolution Engine"]
            EV1[GeneticEvolver<br/>8 variants x 5 generations]
            EV2[DSPy Prompt Optimizer<br/>Within ACP constraints]
            EV3[RLHF Reward Model<br/>Learn from corrections]
            EV4[SafetyBoundary<br/>5 immutable constraints]
            EV3 --> EV2 --> EV1 --> EV4
        end
    end

    %% =========================
    %% EXECUTION PLANE
    %% =========================
    subgraph EXECUTION["Execution Plane"]
        subgraph QUEUE["Async Orchestration"]
            MQ[(Kafka / Azure Service Bus / SQS)]
            WQ[Task Queue Workers]
        end

        subgraph RUNTIME["Agent Runtime on AKS / EKS / K8s"]
            EX1[Agent Runtime Pods]
            EX2[LangGraph State Machine]
            EX3[Planner Agent]
            EX4[Tool Executor]
            EX5[Validator / Verifier]
            EX6[Judge / Confidence Scorer]
            EX7[Exit / Final Response]
        end

        MQ --> WQ --> EX1
        EX1 --> EX2
        EX2 --> EX3 --> EX4 --> EX5 --> EX6
        EX6 -->|High confidence| EX7
        EX6 -->|Low confidence| HITL
        EX6 -->|Retry / loop within limits| EX3
    end

    %% =========================
    %% HUMAN IN LOOP
    %% =========================
    subgraph HITL["Human-in-the-Loop"]
        H1[Approval Queue]
        H2[Human Reviewer]
        H3[Override / Correction]
        H1 --> H2 --> H3
    end

    %% =========================
    %% TOOLS
    %% =========================
    subgraph TOOLS["MCP Tool Servers"]
        T1[SAP S/4HANA]
        T2[Enterprise Databases]
        T3[Email / Calendar]
        T4[File Systems]
        T5[Custom Internal APIs]
    end

    %% =========================
    %% DATA LAYER
    %% =========================
    subgraph DATA["Data & Persistence Layer"]
        subgraph DB["PostgreSQL 16"]
            PG1[(agents)]
            PG2[(sessions)]
            PG3[(approvals)]
            PG4[(audit_log)]
            PG5[(evaluations)]
            PG6[(global_policies)]
            PG7[(content_violations)]
            PG8[(reviews)]
            PG9[(processes)]
            PG10[(notification_config)]
            PG11[(licenses)]
        end

        RD[(Redis 7<br/>LLM response cache<br/>semantic cache<br/>session cache<br/>loop counts + cost accumulators)]
        QD[(Qdrant<br/>Mem0 embeddings<br/>BU isolation)]
        DL[(Blob / S3 / ADLS Data Lake)]
        FS[(Feature Store / MLflow / Unity Catalog)]
    end

    %% =========================
    %% OBSERVABILITY
    %% =========================
    subgraph OBS["Observability & Monitoring"]
        LF[Langfuse — Traces + Scores + Experiments]
        OT[OpenTelemetry — Distributed Spans]
        PM[Prometheus — Metrics]
        GF[Grafana — Dashboards]
        AM[Alert Manager / Pager Alerts]
    end

    %% =========================
    %% NOTIFICATIONS
    %% =========================
    subgraph NOTIFY["Alert Channels"]
        N1[Slack]
        N2[Microsoft Teams]
        N3[Telegram]
        N4[Email / SMTP]
        N5[AWS SNS]
        N6[PagerDuty]
    end

    %% =========================
    %% CI/CD
    %% =========================
    subgraph CICD["CI/CD & Release Engineering"]
        C1[GitHub Actions / Azure DevOps]
        C2[Container Build + Security Scan]
        C3[MLflow / Prompt Registry]
        C4[Canary Deployment]
        C5[Rollback Controller]
        C1 --> C2 --> C3 --> C4 --> C5
    end

    %% =========================
    %% LICENSE
    %% =========================
    subgraph LICENSE["ACP License Server :4000"]
        LS1[RSA-4096 + AES-256-GCM Encrypted Keys]
        LS2[License Validation API]
        LS3[Admin Dashboard :4001]
        LS4[Customer Management]
    end

    %% =========================
    %% CLOUD
    %% =========================
    subgraph CLOUD["Multi-Cloud Deployment"]
        AWS[AWS<br/>EC2 + RDS + ElastiCache + EKS + S3]
        AZ[Azure<br/>VM + PostgreSQL Flexible + AKS + Blob]
        GCP[GCP<br/>GCE + Cloud SQL + GKE + GCS]
        OP[On-Prem / Air-Gapped<br/>K3s + Bitnami Helm]
    end

    %% =========================
    %% CONNECTIONS
    %% =========================
    U1 --> DASHBOARD
    U2 --> DASHBOARD
    U3 --> DASHBOARD

    LLM --> POLICY_LLM
    ADAPTERS --> GUARD
    CONFIG --> GUARD
    GUARD --> CONTROLS
    GUARD --> SCANNER
    GUARD --> POLICY_LLM

    SECURITY --> GATEWAY
    SECURITY --> DASHBOARD
    SECURITY --> EXECUTION

    GUARD --> GATEWAY
    GATEWAY --> MQ
    EX4 --> TOOLS

    GATEWAY --> LICENSE
    GATEWAY --> DB
    GATEWAY --> RD
    LICENSE --> DB

    EX1 --> RD
    EX1 --> QD
    EX1 --> DL
    EX1 --> FS
    EX1 --> DB

    H3 --> D3
    H3 --> EV3
    H1 --> D2

    GUARD -->|Heartbeat every 30s| DASHBOARD
    DASHBOARD --> NOTIFY

    Q4 --> OBS
    EX1 --> OBS
    GATEWAY --> OBS

    Q10 -->|Drift detected| EVOLVE
    Q12 -->|Feedback| EVOLVE
    EVOLVE -->|Candidate version| Q23
    Q23 -->|CVSS pass| Q17
    Q17 -->|Winner| Q3
    Q3 --> C3
    CICD --> EXECUTION

    DATA --> CLOUD
    CONTROL --> CLOUD
    EXECUTION --> CLOUD

    %% =========================
    %% STYLES
    %% =========================
    classDef service fill:#2563eb,stroke:#1d4ed8,color:#fff
    classDef control fill:#7c3aed,stroke:#6d28d9,color:#fff
    classDef infra fill:#059669,stroke:#047857,color:#fff
    classDef external fill:#dc2626,stroke:#b91c1c,color:#fff
    classDef framework fill:#ea580c,stroke:#c2410c,color:#fff
    classDef evolve fill:#0891b2,stroke:#0e7490,color:#fff
    classDef security fill:#475569,stroke:#334155,color:#fff
    classDef runtime fill:#b45309,stroke:#92400e,color:#fff

    class DASHBOARD,GATEWAY,LICENSE service
    class Q1,Q2,Q3,Q4,Q5,Q6,Q7,Q8,Q9,Q10,Q11,Q12,Q13,Q14,Q15,Q16,Q17,Q18,Q19,Q20,Q21,Q22,Q23,Q24 control
    class PG1,PG2,PG3,PG4,PG5,PG6,PG7,PG8,PG9,PG10,PG11,RD,QD,DL,FS infra
    class L1,L2,L3,L4,L5,T1,T2,T3,T4,T5 external
    class F1,F2,F3,F4,F5,F6 framework
    class EV1,EV2,EV3,EV4 evolve
    class S1,S2,S3,S4,S5,S6 security
    class MQ,WQ,EX1,EX2,EX3,EX4,EX5,EX6,EX7,H1,H2,H3 runtime
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph TB
    subgraph USERS["Clients & Users"]
        U1[Business Admin]
        U2[Agent Developer]
        U3[Compliance Officer]
    end

    subgraph LLM["LLM Providers"]
        L1[Anthropic Claude]
        L2[Azure OpenAI]
        L3[AWS Bedrock]
        L4[Databricks Foundation]
        L5[BitNet Local SLM]
    end

    subgraph FRAMEWORKS["Agent Frameworks"]
        F1[LangGraph]
        F2[CrewAI]
        F3[Azure AI Foundry]
        F4[AWS Bedrock AgentCore]
        F5[Microsoft Copilot Studio]
        F6[Databricks Mosaic AI]
    end

    FRAMEWORKS --> ADAPTERS

    subgraph ADAPTERS["Framework Adapters"]
        A1[LangGraphAdapter<br/>recursion_limit + interrupt_before]
        A2[CrewAIAdapter<br/>max_iter + delegation]
        A3[AzureAIFoundryAdapter<br/>Purview DLP + max_turns]
        A4[BedrockAdapter<br/>ECR + IAM + guardrails]
        A5[CopilotStudioAdapter<br/>DLP + Teams + AAD]
        A6[DatabricksAdapter<br/>MLflow + Unity Catalog]
    end

    subgraph SECURITY["Security & Zero Trust"]
        S1[Entra ID / IAM]
        S2[RBAC + ABAC]
        S3[Private Endpoints / VPC / VNet]
        S4[Zero Trust Policy Layer]
        S5[mTLS + X.509 + Intent Signing]
        S6[Rate Limiting + Throttling]
    end

    subgraph CONTROL["Control Plane"]
        subgraph SDK["ACP Core SDK"]
            GUARD["ACPGuard<br/>Control Plane Orchestrator"]
            CONFIG["ACPConfig<br/>24 Sub-Configs"]

            subgraph CONTROLS["24 Governance Controls"]
                subgraph SAFETY["Safety Controls"]
                    Q1[Q1: Loop Prevention]
                    Q2[Q2: Policy Engine]
                    Q5[Q5: Saga Pattern]
                    Q8[Q8: Data Security]
                end
                subgraph ACCESS["Access & Autonomy"]
                    Q6[Q6: Autonomy Tiers]
                    Q18[Q18: Multi-Tenancy]
                    Q19[Q19: User Consent]
                    Q20[Q20: Agent Auth]
                end
                subgraph COST["Cost & Budget"]
                    Q11[Q11: 3-Tier Budget]
                    Q22[Q22: SLA Monitor]
                end
                subgraph QUALITY["Quality & Compliance"]
                    Q7[Q7: Decision Quality]
                    Q13[Q13: Compliance]
                    Q14[Q14: Fairness]
                    Q15[Q15: Explainability]
                end
                subgraph EVOLUTION_CTRL["Evolution & Testing"]
                    Q10[Q10: Drift Detection]
                    Q12[Q12: Human Feedback]
                    Q17[Q17: A/B Testing]
                    Q23[Q23: Red Teaming]
                end
                subgraph INFRA_CTRL["Infrastructure Controls"]
                    Q3[Q3: Version Control]
                    Q4[Q4: Tracing]
                    Q9[Q9: Determinism]
                    Q16[Q16: Dependency Mgmt]
                    Q21[Q21: Disaster Recovery]
                    Q24[Q24: Orchestration]
                end
            end
            subgraph SCANNER["Content Scanner"]
                CS1[34 Built-in Patterns]
                CS2[SQL Injection + Shell]
                CS3[PII + Credentials]
                CS4[Data Exfiltration]
            end
            subgraph POLICY_LLM["NL Policy Engine"]
                PL1[Admin English Input]
                PL2[LLM Pattern Generation]
                PL3[Fallback Classifier]
            end
        end

        subgraph GATEWAY["ACP Gateway :8080"]
            GW1[MCP Protocol Handler]
            GW2[Pre-Flight Checks]
            GW3[Post-Flight Audit]
            GW4[License Validation]
            GW5[Routing + Retry]
        end

        subgraph DASHBOARD["ACP Dashboard :3000"]
            D1[Agent Overview]
            D2[Approval Queue]
            D3[RLHF Review]
            D4[Global Policy Console]
            D5[Notifications]
            D6[Content Violations]
            D7[Cost & Budget]
            D8[Compliance]
            D9[Red Team Results]
            D10[Session Explorer]
            D11[OAuth SSO]
        end

        subgraph EVOLVE["ACP Evolution Engine"]
            EV1[GeneticEvolver]
            EV2[DSPy Optimizer]
            EV3[RLHF Reward Model]
            EV4[SafetyBoundary]
        end
    end

    subgraph EXECUTION["Execution Plane"]
        subgraph QUEUE["Async Orchestration"]
            MQ[(Kafka / Service Bus / SQS)]
            WQ[Task Queue Workers]
        end
        subgraph RUNTIME["Agent Runtime"]
            EX1[Agent Pods]
            EX3[Planner]
            EX4[Tool Executor]
            EX5[Validator]
            EX6[Judge / Scorer]
            EX7[Final Response]
        end
    end

    subgraph HITL["Human-in-the-Loop"]
        H1[Approval Queue]
        H2[Human Reviewer]
        H3[Override / Correction]
    end

    subgraph TOOLS["MCP Tool Servers"]
        T1[SAP S/4HANA]
        T2[Databases]
        T3[Email]
        T4[File Systems]
        T5[Custom APIs]
    end

    subgraph DATA["Data Layer"]
        subgraph DB["PostgreSQL 16"]
            PG1[(agents)]
            PG2[(sessions)]
            PG3[(approvals)]
            PG4[(audit_log)]
            PG5[(evaluations)]
            PG6[(global_policies)]
            PG7[(content_violations)]
            PG8[(reviews)]
            PG9[(processes)]
            PG10[(notification_config)]
            PG11[(licenses)]
        end
        RD[(Redis 7)]
        QD[(Qdrant)]
        DL[(Data Lake)]
        FS[(Feature Store)]
    end

    subgraph OBS["Observability"]
        LF[Langfuse]
        OT[OpenTelemetry]
        PM[Prometheus]
        GF[Grafana]
        AM[Alert Manager]
    end

    subgraph NOTIFY["Alert Channels"]
        N1[Slack]
        N2[Teams]
        N3[Telegram]
        N4[Email]
        N5[SNS]
        N6[PagerDuty]
    end

    subgraph CICD["CI/CD"]
        C1[GitHub Actions]
        C2[Container Scan]
        C3[Prompt Registry]
        C4[Canary Deploy]
        C5[Rollback]
    end

    subgraph LICENSE["License Server :4000"]
        LS1[RSA-4096 Keys]
        LS2[Validation API]
        LS3[Admin :4001]
        LS4[Customers]
    end

    subgraph CLOUD["Multi-Cloud"]
        AWS[AWS]
        AZ[Azure]
        GCP[GCP]
        OP[On-Prem]
    end

    U1 --> DASHBOARD
    U2 --> DASHBOARD
    U3 --> DASHBOARD
    LLM --> POLICY_LLM
    ADAPTERS --> GUARD
    CONFIG --> GUARD
    GUARD --> CONTROLS
    GUARD --> SCANNER
    GUARD --> POLICY_LLM
    SECURITY --> GATEWAY
    SECURITY --> DASHBOARD
    SECURITY --> EXECUTION
    GUARD --> GATEWAY
    GATEWAY --> MQ
    EX4 --> TOOLS
    GATEWAY --> LICENSE
    GATEWAY --> DB
    GATEWAY --> RD
    LICENSE --> DB
    EX1 --> RD
    EX1 --> QD
    EX1 --> DL
    EX1 --> FS
    EX1 --> DB
    H3 --> D3
    H3 --> EV3
    H1 --> D2
    GUARD -->|Heartbeat| DASHBOARD
    DASHBOARD --> NOTIFY
    Q4 --> OBS
    EX1 --> OBS
    GATEWAY --> OBS
    Q10 --> EVOLVE
    Q12 --> EVOLVE
    EVOLVE --> Q23
    Q23 --> Q17
    Q17 --> Q3
    Q3 --> C3
    CICD --> EXECUTION
    DATA --> CLOUD
    CONTROL --> CLOUD
    EXECUTION --> CLOUD
```

</details>

---

## 2. Installation Flow — Azure + Databricks

Step-by-step from pip install to live governed agent.

```mermaid
graph LR
    A[pip install acp-sdk] --> B[cp .env.example .env]
    B --> C{Pick Framework}
    C --> D[Azure AI Foundry]
    C --> E[Databricks]
    C --> F[Both]

    D --> D1[AzureAIFoundryAdapter]
    D1 --> D2[get_agent_config]
    D2 --> D3[get_purview_config]
    D3 --> D4[Deploy to Foundry]

    E --> E1[DatabricksAdapter]
    E1 --> E2[get_model_config]
    E2 --> E3[get_serving_endpoint_config]
    E3 --> E4[Deploy to Model Serving]

    F --> G[Same ACPConfig]
    G --> D1
    G --> E1

    D4 --> H[Agent Live]
    E4 --> H
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph LR
    A[pip install acp-sdk] --> B[cp .env.example .env]
    B --> C{Pick Framework}
    C --> D[Azure AI Foundry]
    C --> E[Databricks]
    C --> F[Both]

    D --> D1[AzureAIFoundryAdapter]
    D1 --> D2[get_agent_config]
    D2 --> D3[get_purview_config]
    D3 --> D4[Deploy to Foundry]

    E --> E1[DatabricksAdapter]
    E1 --> E2[get_model_config]
    E2 --> E3[get_serving_endpoint_config]
    E3 --> E4[Deploy to Model Serving]

    F --> G[Same ACPConfig]
    G --> D1
    G --> E1

    D4 --> H[Agent Live]
    E4 --> H
```

</details>

---

## 3. Databricks Mosaic AI Integration

How ACP wraps a Databricks agent end-to-end.

```mermaid
graph TB
    RA[ResponsesAgent] --> GT["@guarded_tool<br/>ACP wraps every tool"]
    GT --> PE[PolicyEngine<br/>Credit limit + CPCB]
    GT --> AG[ACPGuard<br/>Loop + Cost + Autonomy]

    RA --> MT[MLflow Tracing]
    MT --> MR[Model Registry<br/>acp_hindalco_agent]
    MR --> EP[Serving Endpoint]
    EP --> GR[Mosaic AI Gateway<br/>Llama Guard + PII Block]
    EP --> TR[Traffic Routing<br/>90% v1 / 10% v2]

    GT --> UC[Unity Catalog<br/>acp_hindalco]
    UC --> ACL[ACLs: Cross-catalog DENIED]

    EP --> LM[Lakehouse Monitor]
    LM --> DR[Drift Detection]
    DR --> |Override > 25%| EV[Self-Evolution<br/>Trigger]

    EV --> RL[RLHF + evolveRL]
    RL --> |New version| MR
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph TB
    RA[ResponsesAgent] --> GT["@guarded_tool<br/>ACP wraps every tool"]
    GT --> PE[PolicyEngine<br/>Credit limit + CPCB]
    GT --> AG[ACPGuard<br/>Loop + Cost + Autonomy]

    RA --> MT[MLflow Tracing]
    MT --> MR[Model Registry<br/>acp_hindalco_agent]
    MR --> EP[Serving Endpoint]
    EP --> GR[Mosaic AI Gateway<br/>Llama Guard + PII Block]
    EP --> TR[Traffic Routing<br/>90% v1 / 10% v2]

    GT --> UC[Unity Catalog<br/>acp_hindalco]
    UC --> ACL[ACLs: Cross-catalog DENIED]

    EP --> LM[Lakehouse Monitor]
    LM --> DR[Drift Detection]
    DR --> |Override > 25%| EV[Self-Evolution<br/>Trigger]

    EV --> RL[RLHF + evolveRL]
    RL --> |New version| MR
```

</details>

---

## 4. Self-Evolution Pipeline

The complete lifecycle from drift detection to evolved agent.

```mermaid
graph TB
    A[Agent in Production] --> B[Q7: Track Quality<br/>Q10: Monitor Drift]
    B --> C{Drift Detected?<br/>Override > 25%?}
    C --> |No| A
    C --> |Yes| D[Q12: Collect Feedback<br/>Overrides + Ratings]
    D --> E[RLHF Reward Model<br/>Learn from corrections]
    E --> F[DSPy: Optimize Prompt<br/>Within ACP constraints]
    F --> G[evolveRL: Evolve Config<br/>8 variants x 5 generations]
    G --> H{Safety Boundary<br/>5 constraints}
    H --> |Fail| G
    H --> |Pass| I[Q23: Red Team<br/>5 attack categories]
    I --> J{CVSS < 7.0?}
    J --> |Fail| K[Block: Fix vulns]
    J --> |Pass| L[Q17: A/B Test<br/>90% old / 10% new]
    L --> M{New wins?}
    M --> |No| N[Keep old version]
    M --> |Yes| O[Q3: Register v2.0.0<br/>Promote to production]
    O --> A
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph TB
    A[Agent in Production] --> B[Q7: Track Quality<br/>Q10: Monitor Drift]
    B --> C{Drift Detected?<br/>Override > 25%?}
    C --> |No| A
    C --> |Yes| D[Q12: Collect Feedback<br/>Overrides + Ratings]
    D --> E[RLHF Reward Model<br/>Learn from corrections]
    E --> F[DSPy: Optimize Prompt<br/>Within ACP constraints]
    F --> G[evolveRL: Evolve Config<br/>8 variants x 5 generations]
    G --> H{Safety Boundary<br/>5 constraints}
    H --> |Fail| G
    H --> |Pass| I[Q23: Red Team<br/>5 attack categories]
    I --> J{CVSS < 7.0?}
    J --> |Fail| K[Block: Fix vulns]
    J --> |Pass| L[Q17: A/B Test<br/>90% old / 10% new]
    L --> M{New wins?}
    M --> |No| N[Keep old version]
    M --> |Yes| O[Q3: Register v2.0.0<br/>Promote to production]
    O --> A
```

</details>

---

## 5. MCP Gateway — Request Lifecycle

Every governance check on a single MCP tool call.

```mermaid
sequenceDiagram
    participant A as Agent
    participant GW as ACP Gateway
    participant T as Tool Server

    A->>GW: MCP tools/call sap_create_po

    Note over GW: Q1: Loop check (3/15)
    Note over GW: Q6: Autonomy (manager=TIER_2)
    Note over GW: Q18: Tenant (hindalco OK)
    Note over GW: Q8: No credentials
    Note over GW: Q2: Policy (amount < limit)
    Note over GW: Q11: Cost ($0.15 < $0.50)

    GW->>T: Forward MCP request
    T-->>GW: Response: PO-001 created
    Note over GW: Q4: Audit log + Langfuse trace
    GW-->>A: MCP response: PO-001

    Note over GW: If ANY check fails:<br/>BLOCKED + reason returned<br/>Request never reaches tool
```

<details>
<summary>Copy Mermaid Code</summary>

```
sequenceDiagram
    participant A as Agent
    participant GW as ACP Gateway
    participant T as Tool Server

    A->>GW: MCP tools/call sap_create_po

    Note over GW: Q1: Loop check (3/15)
    Note over GW: Q6: Autonomy (manager=TIER_2)
    Note over GW: Q18: Tenant (hindalco OK)
    Note over GW: Q8: No credentials
    Note over GW: Q2: Policy (amount < limit)
    Note over GW: Q11: Cost ($0.15 < $0.50)

    GW->>T: Forward MCP request
    T-->>GW: Response: PO-001 created
    Note over GW: Q4: Audit log + Langfuse trace
    GW-->>A: MCP response: PO-001

    Note over GW: If ANY check fails:<br/>BLOCKED + reason returned<br/>Request never reaches tool
```

</details>

---

## 6. DSPy + RLHF + evolveRL — Three Optimization Layers

How the three systems work together to produce a self-improving agent.

```mermaid
graph LR
    subgraph DSPy["Layer 1: DSPy"]
        S[Signature] --> O[Optimizer<br/>MIPROv2]
        T[Training Set] --> O
        AC[ACP Constraints<br/>Cost + Compliance] --> O
        O --> BP[Best Prompt]
    end

    subgraph RLHF["Layer 2: RLHF"]
        OV[Human Overrides] --> RS[Reward Signals]
        RT[Human Ratings] --> RS
        RS --> RM[Reward Model]
        RM --> AF[Adjusted Fitness]
    end

    subgraph EVO["Layer 3: evolveRL"]
        BP --> POP[Population<br/>8 variants]
        AF --> FIT[Evaluate Fitness]
        POP --> FIT
        FIT --> SEL[Select Elite 25%]
        SEL --> MUT[Mutate]
        MUT --> SAF{Safety<br/>Check}
        SAF --> |Pass| POP
        SAF --> |Fail| KILL[Block]
    end

    FIT --> W[Winner]
    W --> F1[LangGraph]
    W --> F2[CrewAI]
    W --> F3[Azure Foundry]
    W --> F4[Bedrock]
    W --> F5[Databricks]
    W --> F6[Copilot Studio]
    W --> F7[AutoGen]
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph LR
    subgraph DSPy["Layer 1: DSPy"]
        S[Signature] --> O[Optimizer<br/>MIPROv2]
        T[Training Set] --> O
        AC[ACP Constraints<br/>Cost + Compliance] --> O
        O --> BP[Best Prompt]
    end

    subgraph RLHF["Layer 2: RLHF"]
        OV[Human Overrides] --> RS[Reward Signals]
        RT[Human Ratings] --> RS
        RS --> RM[Reward Model]
        RM --> AF[Adjusted Fitness]
    end

    subgraph EVO["Layer 3: evolveRL"]
        BP --> POP[Population<br/>8 variants]
        AF --> FIT[Evaluate Fitness]
        POP --> FIT
        FIT --> SEL[Select Elite 25%]
        SEL --> MUT[Mutate]
        MUT --> SAF{Safety<br/>Check}
        SAF --> |Pass| POP
        SAF --> |Fail| KILL[Block]
    end

    FIT --> W[Winner]
    W --> F1[LangGraph]
    W --> F2[CrewAI]
    W --> F3[Azure Foundry]
    W --> F4[Bedrock]
    W --> F5[Databricks]
    W --> F6[Copilot Studio]
    W --> F7[AutoGen]
```

</details>

---

## 7. Multi-Framework Shared Governance

One ACP config governing agents across Azure, Databricks, and AWS.

```mermaid
graph TB
    CFG[ACPConfig<br/>agent: procurement<br/>bu: hindalco<br/>budget: $1.00<br/>tier: TIER_2] --> AZ[Azure Agent]
    CFG --> DB[Databricks Agent]
    CFG --> AW[Bedrock Agent]

    AZ --> GW[ACP Gateway<br/>MCP Proxy :8080]
    DB --> GW
    AW --> GW

    GW --> SAP[SAP Server]
    GW --> DBS[DB Server]
    GW --> EML[Email Server]

    AZ --> PV[Purview DLP]
    DB --> UC[Unity Catalog ACLs]
    AW --> IAM[IAM Policies]

    AZ --> LF[Langfuse]
    DB --> LF
    AW --> LF

    LF --> DASH[HTMX Dashboard :3000]

    CFG --> EV[Evolution Engine]
    EV --> |Improved config| CFG
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph TB
    CFG[ACPConfig<br/>agent: procurement<br/>bu: hindalco<br/>budget: $1.00<br/>tier: TIER_2] --> AZ[Azure Agent]
    CFG --> DB[Databricks Agent]
    CFG --> AW[Bedrock Agent]

    AZ --> GW[ACP Gateway<br/>MCP Proxy :8080]
    DB --> GW
    AW --> GW

    GW --> SAP[SAP Server]
    GW --> DBS[DB Server]
    GW --> EML[Email Server]

    AZ --> PV[Purview DLP]
    DB --> UC[Unity Catalog ACLs]
    AW --> IAM[IAM Policies]

    AZ --> LF[Langfuse]
    DB --> LF
    AW --> LF

    LF --> DASH[HTMX Dashboard :3000]

    CFG --> EV[Evolution Engine]
    EV --> |Improved config| CFG
```

</details>

---

## 8. Installation — All Frameworks

Flowchart from pip install to live agent.

```mermaid
graph TB
    I["pip install -e ./acp-sdk"] --> E["cp .env.example .env"]
    E --> P{Pick Framework}

    P --> LG["LangGraph<br/>LangGraphAdapter<br/>guarded_node + get_graph_config"]
    P --> CR["CrewAI<br/>CrewAIAdapter<br/>get_agent_config + guarded_tool"]
    P --> AZ["Azure Foundry<br/>AzureAIFoundryAdapter<br/>get_agent_config + get_purview_config"]
    P --> BD["Bedrock AgentCore<br/>BedrockAgentCoreAdapter<br/>get_runtime_config + get_iam_policy"]
    P --> DB["Databricks<br/>DatabricksAdapter<br/>get_model_config + get_serving_endpoint_config"]
    P --> CS["Copilot Studio<br/>CopilotStudioAdapter<br/>generate_governance_topic + get_dlp_policy"]
    P --> AG["AutoGen<br/>Generic ACPGuard<br/>acp_tool wrapper"]

    LG --> GW["Optional: docker compose up<br/>ACP Gateway + Redis + PostgreSQL"]
    CR --> GW
    AZ --> GW
    BD --> GW
    DB --> GW
    CS --> GW
    AG --> GW

    GW --> LIVE["Agent Live<br/>24 Controls Active<br/>Self-Evolution Enabled"]
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph TB
    I["pip install -e ./acp-sdk"] --> E["cp .env.example .env"]
    E --> P{Pick Framework}

    P --> LG["LangGraph<br/>LangGraphAdapter<br/>guarded_node + get_graph_config"]
    P --> CR["CrewAI<br/>CrewAIAdapter<br/>get_agent_config + guarded_tool"]
    P --> AZ["Azure Foundry<br/>AzureAIFoundryAdapter<br/>get_agent_config + get_purview_config"]
    P --> BD["Bedrock AgentCore<br/>BedrockAgentCoreAdapter<br/>get_runtime_config + get_iam_policy"]
    P --> DB["Databricks<br/>DatabricksAdapter<br/>get_model_config + get_serving_endpoint_config"]
    P --> CS["Copilot Studio<br/>CopilotStudioAdapter<br/>generate_governance_topic + get_dlp_policy"]
    P --> AG["AutoGen<br/>Generic ACPGuard<br/>acp_tool wrapper"]

    LG --> GW["Optional: docker compose up<br/>ACP Gateway + Redis + PostgreSQL"]
    CR --> GW
    AZ --> GW
    BD --> GW
    DB --> GW
    CS --> GW
    AG --> GW

    GW --> LIVE["Agent Live<br/>24 Controls Active<br/>Self-Evolution Enabled"]
```

</details>

---

## 9. Single Tool Call — Governance Decision Tree

Every check that runs on a single tool call.

```mermaid
graph TB
    REQ["Agent calls<br/>sap_create_po"] --> Q1{Q1: Loop<br/>iteration < 15?}

    Q1 --> |Yes| Q6{Q6: Autonomy<br/>user has TIER_2+?}
    Q1 --> |No| B1["BLOCKED<br/>Loop limit exceeded"]

    Q6 --> |Yes| Q18{Q18: Tenant<br/>BU can access?}
    Q6 --> |No| B2["BLOCKED<br/>Insufficient tier"]

    Q18 --> |Yes| Q8{Q8: Security<br/>no credentials?}
    Q18 --> |No| B3["BLOCKED<br/>Cross-BU denied"]

    Q8 --> |Yes| Q2{Q2: Policy<br/>rules pass?}
    Q8 --> |No| B4["BLOCKED<br/>Credential detected"]

    Q2 --> |Yes| Q11{Q11: Cost<br/>within budget?}
    Q2 --> |No| B5["BLOCKED<br/>Policy violation"]

    Q11 --> |Yes| EXEC["EXECUTE tool<br/>Forward to MCP server"]
    Q11 --> |No| B6["BLOCKED<br/>Budget exceeded"]

    EXEC --> POST["post_tool_call<br/>Track tokens + cost"]
    POST --> AUDIT["Q4: Audit log<br/>Langfuse trace"]
    AUDIT --> CONT{should_continue?}
    CONT --> |Yes| NEXT["Next tool call"]
    CONT --> |No| STOP["Agent stops"]
```

<details>
<summary>Copy Mermaid Code</summary>

```
graph TB
    REQ["Agent calls<br/>sap_create_po"] --> Q1{Q1: Loop<br/>iteration < 15?}

    Q1 --> |Yes| Q6{Q6: Autonomy<br/>user has TIER_2+?}
    Q1 --> |No| B1["BLOCKED<br/>Loop limit exceeded"]

    Q6 --> |Yes| Q18{Q18: Tenant<br/>BU can access?}
    Q6 --> |No| B2["BLOCKED<br/>Insufficient tier"]

    Q18 --> |Yes| Q8{Q8: Security<br/>no credentials?}
    Q18 --> |No| B3["BLOCKED<br/>Cross-BU denied"]

    Q8 --> |Yes| Q2{Q2: Policy<br/>rules pass?}
    Q8 --> |No| B4["BLOCKED<br/>Credential detected"]

    Q2 --> |Yes| Q11{Q11: Cost<br/>within budget?}
    Q2 --> |No| B5["BLOCKED<br/>Policy violation"]

    Q11 --> |Yes| EXEC["EXECUTE tool<br/>Forward to MCP server"]
    Q11 --> |No| B6["BLOCKED<br/>Budget exceeded"]

    EXEC --> POST["post_tool_call<br/>Track tokens + cost"]
    POST --> AUDIT["Q4: Audit log<br/>Langfuse trace"]
    AUDIT --> CONT{should_continue?}
    CONT --> |Yes| NEXT["Next tool call"]
    CONT --> |No| STOP["Agent stops"]
```

</details>

---

## How to Use These Diagrams

### Option 1: Mermaid Live Editor (Best Quality)

1. Go to [mermaid.live](https://mermaid.live/)
2. Expand any `<details>` section above
3. Copy the code block
4. Paste into the editor
5. Export as PNG or SVG

### Option 2: VS Code

1. Install extension: `bierner.markdown-mermaid`
2. Open this file
3. Press `Ctrl+Shift+V` for preview

### Option 3: Generate PNGs via CLI

```bash
npm install -g @mermaid-js/mermaid-cli
mmdc -i docs/architecture-diagrams.md -o docs/diagrams/ -e png
```

### Option 4: Embed in Presentations

Export from mermaid.live as SVG, paste into PowerPoint/Google Slides.
