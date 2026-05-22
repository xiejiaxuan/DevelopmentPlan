# Sub-Agent Result Contract

Use this contract when adapting platform-specific sub-agent outputs into `task-executor`.

## Developer Result

Normalize the developer sub-agent output into a dictionary with these fields when possible:

```python
{
    "success": True | False,
    "status": "DONE" | "DONE_WITH_CONCERNS" | "NEEDS_CONTEXT" | "BLOCKED",
    "summary": "...",
    "changes": [...],
    "test_results": [...],
    "concerns": [...],
    "questions": [...],
    "artifacts": {...},
}
```

Normalization guidance:

- `DONE` and `DONE_WITH_CONCERNS` mean the attempt is reviewable
- `NEEDS_CONTEXT` means the controller should provide missing information before retry
- `BLOCKED` means the controller should not retry unchanged

## Checker Result

Normalize the checker sub-agent output into a dictionary with these fields when possible:

```python
{
    "success": True | False,
    "review_passed": True | False,
    "tests_passed": True | False,
    "summary": "...",
    "issues": [...],
    "feedback": [...],
    "test_results": [...],
    "artifacts": {...},
}
```

Normalization guidance:

- `review_passed` gates requirement/spec correctness
- `tests_passed` gates the test suite
- `feedback` should be directly reusable by the next developer cycle
- `success` should only be `True` when the checker completed its work reliably, not merely when the task passed

## Platform Responsibility

The platform adapter, or the receiving agent itself when no dedicated adapter exists, is responsible for:

- Converting the prompt template and payload into platform-specific requests
- Selecting the requested model when supported
- Translating raw model output into the normalized result shape
- Returning enough structured data for the controller to decide whether to continue, retry, or fail
- Reporting whether real developer/checker sub-agents were dispatched

The controller remains responsible for:

- Loop orchestration
- Max cycle and timeout enforcement
- Final pass/fail decision
- task-manager persistence
- Refusing to report success when only placeholder/null agents were used

## Controller Result Metadata

The final controller result should include these artifact fields when possible:

```python
{
    "subagent_mode": "used" | "authorization_required" | "adapter_missing" | "inline_fallback_disallowed" | "not_used",
    "developer_agent": "real" | "placeholder",
    "checker_agent": "real" | "placeholder",
}
```

Rules:

- `subagent_mode: used` means a real developer sub-agent and checker sub-agent were dispatched.
- `authorization_required` means the controller must ask the user before continuing.
- `adapter_missing` means the runtime lacks concrete developer/checker dispatch adapters.
- `inline_fallback_disallowed` means the request attempted current-session fallback, which task-executor must refuse.
- `not_used` must never be presented as normal task-executor success.
