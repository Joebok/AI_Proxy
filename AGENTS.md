# Agent operating instructions

AI_Proxy is a Python transport and execution scheduler for application-owned
workers, queued Ollama HTTP requests, and optional ComfyUI HTTP requests. It
serializes expensive work on a designated worker machine; subscribers own task
prompts, payload schemas, business state, retries, and result harvesting.

Start at [Docs/INDEX.md](Docs/INDEX.md). Read the relevant documents before
significant changes, then inspect their authoritative source and tests. The
existing `Docs/` capitalization is intentional; do not create a second `docs/`
tree. [README.md](README.md) remains the subscriber integration guide.

## Engineering ethos

Apply the global Curious and Responsibly Lazy coding ethos with an emphasis on operational stability.

AI_Proxy is mature, stable infrastructure upon which other applications depend. Reliability, predictable behavior, and continuity of existing contracts carry greater weight than architectural elegance or incremental improvements in code quality.

- Investigate problems sufficiently to understand their root causes, related behavior, and existing reusable implementations.
- Prefer proven implementations and established architectural patterns. Reuse and consolidate behavior where doing so provides a clear engineering benefit.
- Favor conservative, durable changes that accomplish the intended outcome while minimizing disruption to working functionality.
- Undertake task-related refactoring when it meaningfully improves correctness or maintainability and its benefit justifies the regression risk.
- Do not change stable functionality merely because a cleaner or more modern implementation is possible.
- Consider the operational consequences of a regression when weighing immediate implementation effort against future maintenance effort.

Conservatism should inform engineering judgment, not encourage narrow symptom fixes, duplicated implementations, or the avoidance of necessary structural improvements.

## Working agreements

- Apply the global working agreements and Coding Ethos, tempered by AI_Proxy's emphasis on operational stability.
- Explain/review/diagnose/plan requests are read-only unless edits are requested.
- Build/change/fix requests authorize local edits and non-destructive validation necessary to achieve the intended outcome, including proportionate supporting changes and task-related refactoring.
- Codex owns technical investigation, implementation choices, architectural consistency, code quality, validation, and affected documentation within the authorized scope. Resolve routine engineering decisions independently from repository evidence.
- Ask Joe for product intent, changes to operational or subscriber contracts that alter expected behavior, or decisions that cross established approval boundaries.
- Ask before destructive actions, external writes, new production dependencies, or material scope expansion.
- Preserve user changes and unrelated behavior. Exclude unrelated cleanup. Use one agent unless the user explicitly requests delegation.
- Use targeted investigation to identify implementation ownership, existing capabilities, related callers, and shared behavior. Expand investigation when evidence warrants it.
- Follow existing Python patterns: dataclasses for contracts, pathlib paths, argparse CLI, aiohttp/asyncio for HTTP, pytest with `asyncio.run` for scenarios. Prefer existing dependencies and tools; no configured lint/type-check suite.
- Resolve material ambiguity from code/tests first; otherwise ask one concise question. Never silently treat an assumption as implemented behavior.
- Keep a small suite of representative end-to-end tests for current behavior. Do not add tests or expand existing scenarios into new test cases, branches, parameter matrices, compatibility coverage, or coverage targets without Joe's explicit approval. This also applies to tests Codex proposes after a defect. Ask before authoring the test; continue implementation and existing validation without it when feasible. Updating helpers, assertions, and synchronization inside an approved scenario is allowed when its intent stays the same. Joe's approved baseline is five isolated end-to-end scenarios and one explicitly gated live backend lifecycle scenario. No unit tests are authorized beyond it.

## Commands

Use the project virtual environment, not system Python. From the repository root:

```powershell
.\.venv\Scripts\python.exe -m file_proxy.cli --help
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest tests/test_e2e.py::test_file_jobs_wait_for_complete_inputs_and_publish_terminal_results -q
.\.venv\Scripts\python.exe -m pytest tests/test_e2e.py::test_comfyui_settlement_handoff_and_cached_result_survive_restart -q
git diff --check
```

Setup and operational commands, command verification status, and the observed
baseline test failure are in [Docs/DEVELOPMENT.md](Docs/DEVELOPMENT.md). Do not run
`once`, `run`, or `tui` against a real queue just to validate a code change.
The live backend scenario is opt-in; see [DEVELOPMENT.md](Docs/DEVELOPMENT.md).

## Mandatory boundaries

Preserve [Docs/INVARIANTS.md](Docs/INVARIANTS.md): immutable published envelopes,
safe relative paths and inventories, trusted local command registration with
`shell=False`, single-attempt execution, non-preemptive shared scheduling,
backend ownership, and cache-before-history publication. The singleton lock and
execution metadata are local runtime state, not distributed synchronization.
Operate one assigned proxy per queue; do not infer distributed safety from a
local lock. Do not add proxy-wide system prompts or subscriber-specific imports.
Reasoning-policy rewriting has a narrow documented scope; do not generalize it
to task prompt rewriting.

## Planning and documentation maintenance

Before significant implementation: consult the index, retrieve relevant architecture/component/data/invariant documentation, inspect code and tests, and identify affected documentation. Investigate implementation ownership, existing reusable behavior, and affected consumers before selecting an approach.

Cross-component features, complex fixes, and substantial refactors require a written plan before code changes. Routine task-related refactoring does not independently trigger a formal planning requirement.

Establish a coherent solution and shared architectural decisions before dividing implementation into Luna-sized work packets using [plans/README.md](plans/README.md). Consider operational stability and regression risk when selecting the implementation approach. Trivial edits need no plan.

During implementation: synchronize the active plan, record discovered constraints
and dependencies, investigate code/doc contradictions, and record deviations.
Keep unrelated docs untouched; do not invent historical rationale.

After implementation: update affected architecture, interfaces, data, contracts,
or workflows; update the code map when responsibilities/entry points change; add
an ADR for a significant durable design choice. Run the smallest relevant existing
checks, inspect the final diff, and validate documentation links. Record observed
results, complete/archive the plan, and report changed files, failures, unverified
claims, and remaining issues. Documentation maintenance is part of completion;
incidental implementation details do not warrant new documentation.
