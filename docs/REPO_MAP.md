# ACP Platform — Repository Map

Complete annotated hierarchy of every file and directory. Use this for navigation and onboarding.

---

```
acp-platform/
├── .env.example                    # Template for API keys (copy to .env)
├── .gitignore                      # Git ignore rules
├── CHANGELOG.md                    # Version history and release notes
├── CODE_OF_CONDUCT.md              # Contributor code of conduct
├── CONTRIBUTING.md                 # How to contribute (PRs, issues, style)
├── LICENSE                         # MIT License
├── Makefile                        # Build shortcuts (install, test, build-wheel, docker)
├── README.md                       # Main documentation — quick start, 32 active controls, architecture
├── SECURITY.md                     # Security policy and vulnerability reporting
│
│
├── acp-sdk/                        # Core Python SDK — 32 active governance controls + 8 adapters
│   ├── pyproject.toml              # Package config (hatchling, deps, extras: langgraph/crewai/all)
│   ├── setup_cython.py             # Cython compiler for binary-hardened builds (guard, licensing)
│   ├── README.md                   # SDK-specific documentation
│   │
│   ├── acp/                        # Main package — `from acp import govern`
│   │   ├── __init__.py             # Public API exports (govern, ACPGuard, ACPConfig, all 32 active configs)
│   │   ├── govern.py               # 1-line integration: govern(agent, "name", budget=1.0)
│   │   ├── guard.py                # ACPGuard — main orchestrator enforcing all 32 active controls
│   │   ├── config.py               # ACPConfig — dataclasses for all 32 active control configurations
│   │   ├── auto_wrap.py            # Auto-detect framework + wrap all tools with governance
│   │   ├── reporter.py             # Dashboard heartbeat reporter (register, heartbeat, session)
│   │   ├── licensing.py            # License validation client (server + cache + 7-day grace)
│   │   ├── integrity.py            # SHA-256 tamper detection for critical SDK files
│   │   ├── env.py                  # Environment variable helpers
│   │   ├── errors.py               # ACPViolation and error hierarchy
│   │   │
│   │   ├── controls/               # 32 active governance control implementations
│   │   │   ├── loop_guard.py       # Q1:  Loop prevention — iteration caps, circuit breakers, dead-man switch
│   │   │   ├── policy_engine.py    # Q2:  Policy engine — business rules in code, not prompts
│   │   │   ├── policy_llm.py       #      NLP policy generator — English to regex patterns
│   │   │   ├── versioning.py       # Q3:  Version control — prompt registry, shadow deploy, rollback
│   │   │   ├── tracing.py          # Q4:  Tracing — Langfuse + OpenTelemetry integration
│   │   │   ├── saga.py             # Q5:  Saga pattern — compensating transactions, DLQ
│   │   │   ├── autonomy.py         # Q6:  Autonomy tiers — TIER_1 (read) / TIER_2 (supervised) / TIER_3 (auto)
│   │   │   ├── quality.py          # Q7:  Decision quality — business-impact scoring, override rate
│   │   │   ├── security.py         # Q8:  Data security — credential injection detection, vault
│   │   │   ├── determinism.py      # Q9:  Determinism — rules vs LLM flexibility matrix
│   │   │   ├── drift.py            # Q10: Drift detection — baseline comparison, JS divergence
│   │   │   ├── cost.py             # Q11: Cost optimization — 3-tier budget (soft/approval/hard)
│   │   │   ├── feedback.py         # Q12: Human feedback — RLHF collection, reward model
│   │   │   ├── compliance.py       # Q13: Regulatory compliance — EU AI Act, GDPR, OWASP mapping
│   │   │   ├── fairness.py         # Q14: Bias detection — fairness metrics, protected attributes
│   │   │   ├── explainability.py   # Q15: Explainability — CoT logging, decision rationale
│   │   │   ├── dependency.py       # Q16: Dependency management — circuit breakers, fallbacks
│   │   │   ├── experiment.py       # Q17: A/B testing — multi-armed bandit, canary deploys
│   │   │   ├── tenant.py           # Q18: Multi-tenancy — BU isolation, data access control
│   │   │   ├── consent.py          # Q19: User consent — granular permissions, GDPR erasure
│   │   │   ├── agent_auth.py       # Q20: Agent authentication — X.509, intent signing
│   │   │   ├── disaster_recovery.py # Q21: Disaster recovery — state checkpoints, failover
│   │   │   ├── sla.py              # Q22: Performance SLAs — error budgets, p95 latency
│   │   │   ├── redteam.py          # Q23: Red teaming — adversarial attacks, CVSS scoring
│   │   │   ├── orchestration.py    # Q24: Multi-agent orchestration — deadlock detection
│   │   │   ├── content_scanner.py  #      Content scanner — 34 patterns for SQL/shell/PII/creds
│   │   │   ├── notifier.py         #      Notifications — Slack, Teams, Telegram, Email, SNS, PagerDuty
│   │   │   ├── swarm.py            #      Swarm governance — 200+ agent coordination
│   │   │   └── orchestrator_planner.py # Planner-orchestrator-worker architecture
│   │   │
│   │   ├── adapters/               # Framework-specific integration adapters
│   │   │   ├── langgraph.py        # LangGraph — guarded_node, guarded_tool, recursion_limit
│   │   │   ├── bedrock_agentcore.py # AWS Bedrock AgentCore — gateway interceptor, IAM, A2A
│   │   │   ├── databricks.py       # Databricks — Unity Catalog, MLflow, Inference Tables
│   │   │   ├── crewai.py           # CrewAI — task/agent wrapping
│   │   │   ├── azure_ai.py         # Azure AI Foundry — prompt flow integration
│   │   │   └── copilot_studio.py   # Microsoft Copilot Studio — topic/action wrapping
│   │   │
│   │   ├── memory/                 # Persistent agent memory
│   │   │   ├── __init__.py         # Memory module exports
│   │   │   └── acp_memory.py       # BU-isolated memory store with GDPR erasure
│   │   │
│   │   ├── observability/          # Tracing and monitoring integrations
│   │   │   ├── __init__.py         # Observability exports
│   │   │   └── langfuse_callback.py # Langfuse callback handler for deep tracing
│   │   │
│   │   └── plugins/               # Plugin system (extensibility point)
│   │       └── __init__.py         # Plugin registry
│   │
│   └── tests/                      # SDK test suite (128 tests)
│       ├── test_guard.py           # Guard pipeline tests (pre/post tool call, finalize)
│       ├── test_config.py          # Config validation and defaults
│       ├── test_cost.py            # 3-tier budget enforcement tests
│       ├── test_loop_guard.py      # Iteration and token budget tests
│       ├── test_policy_engine.py   # Policy rule enforcement tests
│       ├── test_adapters.py        # All 6 adapter tests
│       ├── test_langgraph_adapter.py # LangGraph-specific adapter tests
│       ├── test_databricks_adapter.py # Databricks-specific adapter tests
│       ├── test_all_controls.py    # Integration test for all 32 active controls
│       ├── test_swarm.py           # Swarm coordination tests
│       ├── test_memory.py          # Memory persistence and BU isolation tests
│       └── test_langfuse_callback.py # Observability callback tests
│
│
├── acp-dashboard/                  # Governance dashboard — HTMX + FastAPI + PostgreSQL
│   ├── app.py                      # FastAPI backend — agents, approvals, sessions, WebSocket, OAuth
│   ├── db.py                       # SQLAlchemy ORM — AgentModel, SessionModel, 14 tables total
│   ├── default_policies.py         # 30 pre-loaded safety policies (SQL, infra, PII, creds, code)
│   ├── metrics.py                  # Prometheus metrics exporter
│   ├── requirements.txt            # Python dependencies
│   ├── Dockerfile                  # Container image for dashboard
│   ├── alembic.ini                 # Alembic migration config
│   │
│   ├── alembic/versions/           # Database migrations
│   │   ├── 001_initial_schema.py   # Core tables: agents, sessions, approvals, audit, policies
│   │   └── 002_add_control_tables.py # Control status, compliance scores, drift, memories
│   │
│   ├── templates/                  # Jinja2 HTML templates
│   │   ├── dashboard.html          # Main dashboard — 21 tabs, HTMX auto-refresh
│   │   ├── login.html              # OAuth login page (Google + Microsoft)
│   │   └── partials/               # HTMX partial templates (28 components)
│   │       ├── metrics_cards.html  # Top-level KPIs (tool calls, cost, blocked, accuracy)
│   │       ├── agents_table.html   # Active agents table with status indicators
│   │       ├── agent_detail.html   # Single agent detail view (metrics, config, history)
│   │       ├── agent_register_form.html # Agent registration form (with workflow/sub-agents)
│   │       ├── controls_grid.html  # 36-control status grid (Q1-Q36; 33 active)
│   │       ├── control_detail.html # Single control drill-down
│   │       ├── approvals_queue.html # Pending TIER_2/TIER_3 approval cards
│   │       ├── review_queue.html   # LLM evaluation reviews for RLHF
│   │       ├── audit_table.html    # Paginated audit log with JSON drill-down
│   │       ├── audit_detail.html   # Single audit entry detail
│   │       ├── cost_chart.html     # Chart.js daily cost bar chart
│   │       ├── cost_detail.html    # Cost breakdown by agent
│   │       ├── drift_chart.html    # Accuracy + override rate line charts
│   │       ├── compliance_detail.html # Compliance framework scores
│   │       ├── compliance_gaps.html # Gap analysis per framework
│   │       ├── sessions_list.html  # Session traces grouped by session_id
│   │       ├── evaluations_list.html # LLM-as-judge evaluation results
│   │       ├── memory_view.html    # Agent memory browser (BU-isolated)
│   │       ├── process_cards.html  # Business process cards with sub-agents
│   │       ├── global_policies.html # Admin policy console (CRUD + AI generation)
│   │       ├── notification_settings.html # Multi-channel notification config
│   │       ├── license_status.html # License tier, agents, expiry countdown
│   │       ├── managed_agents.html # Client-managed agent view
│   │       ├── client_view.html    # White-label customer dashboard
│   │       └── metric_detail.html  # Single metric drill-down
│   │
│   └── static/                     # Frontend assets
│       └── style.css               # Dashboard CSS (light theme)
│
│
├── acp-gateway/                    # MCP-native governance proxy
│   ├── Dockerfile                  # Container image for gateway
│   ├── requirements.txt            # Python dependencies
│   └── app/
│       ├── main.py                 # FastAPI app — tool interception, policy check, rate limiting
│       └── metrics.py              # Prometheus metrics for gateway
│   └── policies/
│       └── acp_governance.rego     # OPA Rego policy rules
│
│
├── acp-license-server/             # Enterprise licensing microservice
│   ├── app.py                      # FastAPI — generate, validate, revoke, heartbeat endpoints
│   ├── crypto.py                   # RSA-4096 + AES-256-GCM + HMAC-SHA512 encryption
│   ├── admin_dashboard.py          # HTMX admin UI — customer + license management
│   ├── requirements.txt            # Python dependencies
│   ├── Dockerfile                  # Container image for license server
│   ├── keys/                       # RSA key pair (generated on first run)
│   │   ├── private.pem             # RSA-4096 private key (DO NOT SHARE)
│   │   └── public.pem              # RSA-4096 public key (embedded in SDK)
│   └── deploy/
│       └── userdata.sh             # EC2/VM bootstrap script
│
│
├── acp-evolve/                     # Self-evolution engine
│   ├── pyproject.toml              # Package config
│   ├── acp_evolve/
│   │   ├── __init__.py             # DSPy + evolveRL + RLHF exports
│   │   ├── genetic.py              # Genetic algorithm — evolveRL-inspired evolution
│   │   ├── rlhf.py                 # RLHF — reward model + preference learning
│   │   ├── fitness.py              # Fitness functions — quality + compliance + cost
│   │   └── safety_constraints.py   # Hard safety boundaries evolution cannot cross
│   └── tests/
│       ├── __init__.py
│       └── test_evolution.py       # Evolution engine tests
│
│
├── acp-demo/                       # Reference procurement agent
│   ├── README.md                   # Demo documentation
│   ├── agent/
│   │   └── procurement_agent.py    # Complete procurement workflow with all 32 active controls
│   ├── config/
│   │   └── acp_config.yaml         # YAML-based ACP configuration
│   ├── evolution/
│   │   └── evolve_config.py        # Evolution parameters for demo agent
│   └── tools/
│       └── sap_tools.py            # Simulated SAP tools (query, create PO, etc.)
│
│
├── examples/                       # Production examples for all frameworks
│   ├── README.md                   # Examples overview and usage guide
│   ├── demo_procurement_agent.py   # Interactive demo showing all 32 active controls
│   ├── real_governed_agent.py      # Production agent — license + 32 active controls + heartbeat
│   ├── _generate_e2e.py            # Generator script for framework E2E demos
│   │
│   ├── langgraph/                  # LangGraph framework examples
│   │   ├── 01_local_mock.py        # Quick local demo (no cloud needed)
│   │   ├── 02_complete_e2e_demo.py # Full lifecycle: bootstrap → drift → evolve → deploy
│   │   └── governed_langgraph_agent.py # REAL governed agent — auto-registers with dashboard
│   │
│   ├── bedrock_agentcore/          # AWS Bedrock AgentCore examples
│   │   ├── 01_local_mock.py        # Quick local demo
│   │   ├── 02_complete_e2e_demo.py # Full lifecycle demo
│   │   └── governed_bedrock_agent.py # REAL governed agent — knowledge retrieval workflow
│   │
│   ├── databricks/                 # Databricks framework examples
│   │   ├── README.md               # Databricks integration guide
│   │   ├── 01_local_mock.py        # Quick local demo
│   │   ├── 02_databricks_agent.py  # Databricks-specific agent
│   │   ├── 03_notebook.py          # Notebook-style integration
│   │   ├── 04_complete_e2e_demo.py # Full lifecycle demo (largest — 800+ lines)
│   │   ├── 05_architecture_diagram.md # Architecture diagrams
│   │   ├── 06_databricks_notebook_cells.py # Ready-to-paste notebook cells
│   │   └── governed_databricks_agent.py # REAL governed agent — analytics pipeline
│   │
│   ├── crewai/                     # CrewAI framework examples
│   │   ├── 01_local_mock.py        # Quick local demo
│   │   └── 02_complete_e2e_demo.py # Full lifecycle demo
│   │
│   ├── azure_foundry/              # Azure AI Foundry examples
│   │   ├── 01_local_mock.py        # Quick local demo
│   │   └── 02_complete_e2e_demo.py # Full lifecycle demo
│   │
│   ├── copilot_studio/             # Microsoft Copilot Studio examples
│   │   ├── 01_local_mock.py        # Quick local demo
│   │   └── 02_complete_e2e_demo.py # Full lifecycle demo
│   │
│   ├── autogen/                    # Microsoft AutoGen examples
│   │   ├── 01_local_mock.py        # Quick local demo
│   │   └── 02_complete_e2e_demo.py # Full lifecycle demo
│   │
│   ├── agentcore_4_agents/         # 4-agent system on AWS Bedrock AgentCore
│   │   ├── README.md               # Deployment guide with all source code
│   │   ├── Dockerfile              # Multi-agent container
│   │   ├── deploy.sh               # AWS deployment script
│   │   ├── entrypoint.py           # Container entrypoint
│   │   ├── orchestrator.py         # Agent orchestrator
│   │   ├── run_local.py            # Local testing script
│   │   ├── rag_bot/agent.py        # RAG agent — document search
│   │   ├── scraper/agent.py        # Web scraper agent
│   │   ├── nlp_sql/agent.py        # NLP-to-SQL agent
│   │   ├── analyzer/agent.py       # Analysis/synthesis agent
│   │   └── shared/                 # Shared config and policies
│   │       ├── __init__.py
│   │       ├── config.py           # Shared ACP configuration
│   │       └── policies.py         # Shared policy definitions
│   │
│   ├── databricks_mosaic/          # 4-agent system on Databricks Mosaic AI
│   │   ├── README.md               # Databricks deployment guide
│   │   ├── 01_setup.py             # Workspace setup
│   │   ├── 02_rag_bot.py           # RAG agent on Databricks
│   │   ├── 03_nlp_sql.py           # NLP-to-SQL agent
│   │   └── 04_orchestrator.py      # Multi-agent orchestrator
│   │
│   ├── langgraph_supervisor_200/   # 200-agent LangGraph supervisor
│   │   ├── README.md               # Architecture and deployment
│   │   ├── Dockerfile              # Container image
│   │   ├── docker-compose.yml      # Local multi-container setup
│   │   ├── azure-deploy.sh         # Azure Container Apps deployment
│   │   ├── app.py                  # FastAPI supervisor app
│   │   ├── agents.py               # Agent definitions
│   │   ├── config.py               # Configuration
│   │   ├── tools.py                # Tool definitions
│   │   └── requirements.txt        # Dependencies
│   │
│   ├── finops_agent_aws/           # FinOps agent on AWS Bedrock
│   │   ├── README.md               # FinOps documentation
│   │   ├── agent_universal.py      # Universal agent (any cloud)
│   │   ├── agent_with_acp.py       # Agent with full ACP governance
│   │   ├── test_acp_locally.py     # Local test script
│   │   └── test_live_aws.py        # Live AWS test
│   │
│   ├── azure_deployment/           # Azure deployment example
│   │   ├── README.md               # Azure deployment guide
│   │   ├── deploy_azure.sh         # Deployment script
│   │   └── test_azure.py           # Azure integration test
│   │
│   ├── ms_agent_framework/         # Microsoft Agent Framework 1.0
│   │   ├── 01_live_azure_test.py   # Live Azure test with GPT-4.1
│   │   └── 02_copilot_style_agent.py # Copilot-style conversational agent
│   │
│   ├── swarm/                      # Multi-agent swarm
│   │   └── 01_200_agent_swarm.py   # 200 agents with global budget + rate limiting
│   │
│   ├── self_evolving/              # Self-evolving agents
│   │   └── 01_self_evolving_agent.py # Agent that improves itself via genetic algo
│   │
│   ├── rlhf_loop/                  # RLHF feedback loop
│   │   └── 01_full_rlhf_demo.py    # Human feedback → reward model → evolution
│   │
│   ├── mcp_gateway/                # MCP gateway integration
│   │   └── 01_full_mcp_demo.py     # Governance proxy demo
│   │
│   ├── dspy_optimization/          # DSPy prompt optimization
│   │   └── 01_full_dspy_demo.py    # Prompt optimization with ACP safety
│   │
│   └── orchestrator_planner/       # Planner-worker pattern
│       └── 01_planner_orchestrator_workers.py # Planner distributes work to governed workers
│
│
├── infra/                          # Deployment infrastructure
│   │
│   ├── docker-compose/             # Local development stack
│   │   ├── docker-compose.yml      # Full stack: dashboard + gateway + license + postgres + redis + qdrant
│   │   ├── .env.example            # Environment variable template
│   │   ├── prometheus.yml          # Prometheus scrape config
│   │   ├── alertmanager.yml        # Alert routing config
│   │   ├── alerts/
│   │   │   └── acp-alerts.yml      # Alert rules (budget exceeded, agent down, drift)
│   │   └── grafana/
│   │       ├── dashboards/
│   │       │   └── acp-overview.json # Grafana dashboard JSON
│   │       └── provisioning/
│   │           ├── dashboards/
│   │           │   └── dashboard.yml # Dashboard provisioner
│   │           └── datasources/
│   │               └── prometheus.yml # Prometheus datasource
│   │
│   ├── terraform/                  # Infrastructure as Code
│   │   ├── README.md               # Terraform overview and usage
│   │   │
│   │   ├── aws/                    # AWS deployment (VPC + RDS + ALB + EC2)
│   │   │   ├── main.tf             # VPC, subnets, RDS PostgreSQL, ElastiCache, 3 EC2, ALB + HTTPS
│   │   │   ├── variables.tf        # Region, DB password, instance type, git_repo_url, sdk_install_mode
│   │   │   ├── outputs.tf          # ALB DNS, RDS endpoint, instance IPs
│   │   │   ├── userdata.sh.tpl     # EC2 bootstrap (deploy_mode: git/binary, sdk_install_mode: pip/source)
│   │   │   └── README.md           # AWS-specific deployment guide
│   │   │
│   │   ├── azure/                  # Azure deployment (VNet + PostgreSQL Flex + App Gateway + VMs)
│   │   │   ├── main.tf             # VNet, subnets, PostgreSQL Flexible, Redis, 3 VMs, App Gateway
│   │   │   ├── variables.tf        # Location, VM size, SSH key, ssh_allowed_cidrs, sdk_install_mode
│   │   │   ├── outputs.tf          # App Gateway IP, PostgreSQL FQDN, VM IPs
│   │   │   └── README.md           # Azure-specific deployment guide
│   │   │
│   │   ├── databricks/             # Databricks governance (Unity Catalog + per-BU isolation)
│   │   │   ├── main.tf             # Catalogs, schemas, grants, cluster policy, MLflow, jobs per BU
│   │   │   ├── variables.tf        # Host, token, business_units list, cluster config
│   │   │   ├── outputs.tf          # Catalog names, cluster ID, experiment paths
│   │   │   └── README.md           # Databricks deployment guide
│   │   │
│   │   ├── gcp/                    # GCP deployment (stub — not yet implemented)
│   │   │   └── main.tf             # Placeholder with module references
│   │   │
│   │   ├── on-prem/                # On-premises K3s/K8s deployment
│   │   │   └── main.tf             # Helm releases for PostgreSQL, Redis, gateway, dashboard
│   │   │
│   │   └── modules/                # Reusable Terraform modules
│   │       ├── database/main.tf    # PostgreSQL — AWS RDS or Azure Flexible Server
│   │       ├── cache/main.tf       # Redis — AWS ElastiCache or Azure Cache
│   │       ├── storage/main.tf     # Object storage — S3 or Azure Blob
│   │       ├── networking/main.tf  # VPC/VNet with subnets and security groups
│   │       └── kubernetes/main.tf  # Namespaces, RBAC, service accounts
│   │
│   ├── helm/                       # Kubernetes Helm charts
│   │   ├── acp-gateway/            # Gateway Helm chart
│   │   │   ├── Chart.yaml          # Chart metadata (v0.1.0)
│   │   │   ├── values.yaml         # Default values (3 replicas, HPA, PDB)
│   │   │   └── templates/
│   │   │       ├── deployment.yaml # Gateway deployment
│   │   │       ├── service.yaml    # ClusterIP service
│   │   │       ├── hpa.yaml        # Horizontal Pod Autoscaler (2-10 replicas)
│   │   │       └── pdb.yaml        # Pod Disruption Budget
│   │   │
│   │   ├── acp-dashboard/          # Dashboard Helm chart
│   │   │   ├── Chart.yaml          # Chart metadata (v0.2.0)
│   │   │   ├── values.yaml         # Default values (2 replicas, OAuth, ingress)
│   │   │   └── templates/
│   │   │       └── deployment.yaml # Dashboard deployment
│   │   │
│   │   ├── acp-evolve/README.md    # Evolution engine Helm (planned)
│   │   ├── acp-observability/README.md # Observability stack Helm (planned)
│   │   │
│   │   └── values/                 # Cloud-specific value overrides
│   │       ├── values-aws.yaml     # AWS — NLB, RDS connection, ALB ingress
│   │       ├── values-azure.yaml   # Azure — internal LB, PostgreSQL Flex, App Gateway
│   │       ├── values-gcp.yaml     # GCP — Cloud SQL, Memorystore
│   │       └── values-onprem.yaml  # On-prem — NodePort, local DB, no ingress
│   │
│   └── air-gapped/                 # Offline deployment bundle
│       ├── README.md               # Air-gapped deployment guide
│       ├── image-list.txt          # Container images to package (gateway, dashboard, license, postgres, redis)
│       ├── package.sh              # Connected env: pull images + build wheel + create tar.gz
│       └── load.sh                 # Air-gapped env: load images + install wheel + setup
│
│
├── docs/                           # Documentation (27+ files)
│   ├── REPO_MAP.md                 # THIS FILE — repository hierarchy
│   ├── NEXT_SESSION_PLAN.md        # Session planning and audit checklist
│   ├── ACP_Complete_Guide.md       # Full reference: architecture, controls, deployment, licensing
│   │
│   ├── getting-started.md          # 5-line quick start to production example
│   ├── acp-35-controls.md          # All 32 active controls with code examples
│   ├── architecture.md             # System design and data flow
│   ├── architecture-diagrams.md    # 9 Mermaid diagrams with copyable code
│   ├── dashboard-guide.md          # HTMX dashboard with approvals, review queue, processes
│   ├── agent-management-guide.md   # How to add and monitor 200 agents
│   ├── environment-setup.md        # All API keys and config variables
│   ├── oauth-setup.md              # Google + Microsoft SSO configuration
│   ├── langfuse-setup.md           # Deep Langfuse observability integration
│   ├── evolution-guide.md          # DSPy + evolveRL + RLHF guide
│   ├── testing-guide.md            # 3 ways to test (unit, demo, gateway)
│   ├── production-deployment.md    # Deploy on Databricks, Azure, AWS, K8s, containers
│   ├── client-onboarding-guide.md  # End-to-end: infrastructure, dashboard, first agent, go-live
│   ├── databricks-production-setup.md # Databricks-specific production setup
│   │
│   ├── compliance/                 # Regulatory mapping documents
│   │   ├── eu-ai-act-mapping.md    # EU AI Act article-to-control mapping
│   │   ├── gdpr-mapping.md         # GDPR article-to-control mapping
│   │   └── owasp-llm-mapping.md    # OWASP LLM Top 10 mapping
│   │
│   ├── deployment/                 # Deployment-specific guides
│   │   ├── docker.md               # Docker Compose quick start
│   │   └── gateway.md              # ACP Gateway API reference
│   │
│   ├── enterprise-deployment/      # Enterprise deployment playbook
│   │   ├── README.md               # Enterprise overview
│   │   ├── 01-installation.md      # Installation procedures
│   │   ├── 02-configuration.md     # Configuration reference
│   │   ├── 03-agent-onboarding.md  # Agent onboarding process
│   │   ├── 04-operations.md        # Day-2 operations
│   │   ├── 05-licensing.md         # License management
│   │   ├── 06-security.md          # Security hardening
│   │   ├── 07-binary-distribution.md # Binary SDK distribution
│   │   └── 08-sso-integration.md   # SSO setup (Google, Microsoft, SAML)
│   │
│   ├── framework-guides/           # Per-framework integration guides
│   │   ├── langgraph.md            # LangGraph integration
│   │   ├── bedrock.md              # AWS Bedrock AgentCore integration
│   │   ├── databricks.md           # Databricks Agent Framework integration
│   │   ├── crewai.md               # CrewAI integration
│   │   ├── azure-ai.md             # Azure AI Foundry integration
│   │   ├── copilot-studio.md       # Microsoft Copilot Studio integration
│   │   └── ms-agent-framework.md   # Microsoft Agent Framework 1.0
│   │
│   ├── images/                     # Documentation images
│   │   └── acp-complete-architecture.png # Architecture diagram
│   │
│   ├── proposals/                  # Business proposals
│   │   ├── ACP_BFSI_Market_Problem_Statement.docx # BFSI market analysis
│   │   └── HDFC_Securities_ACP_Proposal.docx      # HDFC Securities proposal
│   │
│   └── runbooks/                   # Operational runbooks
│       └── README.md               # Runbook index
│
│
└── .github/                        # GitHub configuration
    └── (workflows, issue templates, etc.)
```

---

## Quick Reference — Key Files by Task

| Task | Key File(s) |
|------|-------------|
| **Add governance to any agent** | `acp-sdk/acp/govern.py` |
| **Understand governance pipeline** | `acp-sdk/acp/guard.py` |
| **Configure controls** | `acp-sdk/acp/config.py` |
| **Add a new framework adapter** | `acp-sdk/acp/adapters/` |
| **Add a new governance control** | `acp-sdk/acp/controls/` |
| **Modify dashboard UI** | `acp-dashboard/templates/partials/` |
| **Modify dashboard API** | `acp-dashboard/app.py` |
| **Change database schema** | `acp-dashboard/db.py` + `alembic/versions/` |
| **Modify gateway policies** | `acp-gateway/policies/acp_governance.rego` |
| **Manage licenses** | `acp-license-server/app.py` + `crypto.py` |
| **Deploy to AWS** | `infra/terraform/aws/main.tf` |
| **Deploy to Azure** | `infra/terraform/azure/main.tf` |
| **Deploy to Databricks** | `infra/terraform/databricks/main.tf` |
| **Deploy locally** | `infra/docker-compose/docker-compose.yml` |
| **Build SDK wheel** | `Makefile` → `make build-wheel` |
| **Run tests** | `acp-sdk/tests/` → `make test` |
| **Run governed agents** | `examples/*/governed_*_agent.py` |

---

*Generated: 2026-04-08*
