# SOVEN — System Architecture

**Version:** 0.1.0  
**Stage:** Foundation and Education

## 1. Purpose

SOVEN is a modular personal AI command system designed to coordinate multiple AI models, specialized agents, tools, and automated workflows.

Its purpose is to act as the central coordination layer for future personal and business operations.

## 2. Core Architecture

SOVEN will be organized into six primary layers.

### Layer 1 — Core
The central system responsible for initialization, configuration, coordination, and system status.

### Layer 2 — Intelligence
Connects external AI models through APIs.

Potential providers:
- OpenAI
- Anthropic Claude
- Google Gemini
- xAI Grok

SOVEN must remain independent of any single provider.

### Layer 3 — Agents
Specialized workers assigned to specific tasks.

Examples:
- Research Agent
- Content Agent
- Development Agent
- Business Operations Agent
- Finance Agent

### Layer 4 — Tools
External capabilities agents can use, such as:
- Web research
- File management
- Python execution
- Video production
- Data analysis

### Layer 5 — Departments
Organizes agents and workflows around larger responsibilities.

Initial departments:
- Content Operations
- Research and Intelligence
- Software Development
- Business Operations
- Finance and Resource Management

Content Operations is the first department running on its own:
`soven/studio/` gives each channel (Averageklips, Lost Sheep) five agents
(research, production, quality control, publishing, analytics) registered in
the AgentRegistry as `<channel>.<role>`, and an operator that runs them,
recovers from failures and keeps an operations journal (`stats/ops/`).

Business Operations has its first module: `soven/commerce/` (GREY EVERSTEAD).
Phases 1 and 2 (foundation, research and drafts) are built on simulated data;
nothing external is connected. See
`docs/commerce/ARCHITECTURE.md`.

### Layer 6 — Memory and Data
Stores approved information, project history, configurations, and operational records.

## 3. Coordination Flow

1. A user submits a request.
2. SOVEN identifies the task.
3. The system selects an appropriate agent.
4. The agent requests the required model or tools.
5. Results are evaluated.
6. SOVEN returns the result or requests human approval.

## 4. Security and Authority

- Human approval is required for consequential actions.
- Financial commitments remain under human control.
- API keys and credentials must never be stored in public repositories.
- Agents receive only the permissions necessary for their tasks.
- Important actions must be logged.
- Spending limits must be enforced.

## 5. Development Principles

- Modular architecture
- Model independence
- Clear documentation
- Testable components
- Incremental development
- Responsible automation
- Expandability

## 6. Initial Development Roadmap

**Phase 1:** Establish the Python project and core.

**Phase 2:** Build configuration and system settings.

**Phase 3:** Connect the first AI model through an API.

**Phase 4:** Build the agent coordination layer.

**Phase 5:** Develop the first Content Operations workflow.

**Phase 6:** Introduce memory, monitoring, and additional departments.

## 7. Current Status

SOVEN has an initialized Python core and a GitHub repository.

The system is currently in its foundation and education stage.