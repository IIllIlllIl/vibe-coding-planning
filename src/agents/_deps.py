"""Shared agent dependency imports (mini-swe-agent 1.17.5).

Provides lazy imports, model/agent construction helpers, and output
extraction utilities adapted to the mini-swe-agent 1.17.5 API surface.
"""

from __future__ import annotations

import logging
import urllib.parse
from typing import Any, Callable

from src.exceptions import FatalError, PermanentProviderError

logger = logging.getLogger(__name__)
_MINI_SWE_AGENT_VERSION = "1.17.5"

# This is transport documentation for mini-swe-agent's existing action parser,
# not task or software-engineering guidance. Keep it centralized so every
# DefaultAgent receives the same parser contract.
DEFAULT_ACTION_PROTOCOL = """\
## Mini-swe action protocol

Parser input: your entire assistant response as one string.
Parser output: a list of shell bodies captured from executable bash blocks.

```python
actions = re.findall(r"```bash\\s*\\n(.*?)\\n```", response_text, re.DOTALL)
if len(actions) == 1:
    execute(actions[0].strip())
else:
    reject_the_entire_response_without_execution()
```

One fenced `bash` block is one action even if it contains multiple shell
commands. Plain text outside the block is not executed. XML tags such as
`<bash>...</bash>` are not recognized.

Valid response:

Optional plain-text reasoning about the next action.

```bash
pwd
ls -la
```

Do not include more than one fenced bash block in a response. Do not write or
simulate bash blocks for later steps before receiving the actual observation.
After sending the block for the current step, wait for the environment's
observation before choosing the next step. Tool-derived facts must come from
actual environment observations. Proposed or rejected commands provide no
observations; statements in your own response are not tool results.
Before sending, check that your entire reply contains exactly one executable
bash block for the current step, and that no claimed tool result depends on
a command whose observation has not returned. Perform this check without
adding another executable block or a separate self-check report.
To finish, execute one bash block whose successful stdout starts with the exact
line COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT, followed by the complete payload
required by the task's output contract. This marker ends the session; merely
printing a payload without it is another tool observation, not a submission.
For example, after writing the required payload to /tmp/final_output, execute
`printf '%s\\n' COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && cat /tmp/final_output`
inside your single bash block.
Prepare the payload first, then emit the marker and read the completed file to
stdout. A command such as `cat > /tmp/final_output` writes a file; it does not
emit the payload. Do not put file creation after the marker. For JSON, validate
the completed file before the marker, for example using `python3 -m json.tool`.

Emit no commentary or other output before the marker. Ensure payload preparation
succeeded before emitting it. For a JSON task, the payload must be one valid JSON
object with the task's exact fields, not YAML, a bare array or a code fence.
"""

# Keep the execution protocol identical across every project agent built on
# mini-swe-agent's DefaultAgent. This parser-exact feedback retains the
# official match count while adding the observed missing fact that a rejected
# response was not executed. It is deliberately a fixed adapter-level protocol
# rather than an experiment prompt/config option: it does not alter which
# actions are valid, only the feedback after DefaultAgent has rejected one.
DEFAULT_FORMAT_ERROR_TEMPLATE = """\
Your previous response was rejected before execution. None of its text or
commands ran.

To obtain the results of a rejected command, resend the commands needed for
the current step in one correctly formatted bash block. There are no results
to retrieve from the rejected response. Observations from earlier successful
steps remain available; they do not need to be repeated.

The parser received your entire previous assistant response as one string. It
recognized {{actions|length}} executable bash code blocks. One complete bash
code block counts as one action, even if it contains multiple shell commands.
The response runs only when this number is exactly 1; with 0 or more than 1,
the parser rejects the entire response.

Here is the parser logic to compare against your previous response:

```python
actions = re.findall(r"```bash\\s*\\n(.*?)\\n```", response_text, re.DOTALL)
if len(actions) == 1:
    execute(actions[0].strip())
else:
    reject_the_entire_response_without_execution()
```

The opening fence therefore uses three backticks followed by lowercase `bash`
and a newline; the closing three backticks begin on a new line. XML-style tags
such as `<bash>...</bash>` are not recognized.

Return a corrected response with exactly one bash block. That block may contain
multiple shell commands needed for the current step. Do not include additional
bash blocks for later steps or simulate a sequence of future actions. After
this one block is executed, wait for its actual observation before deciding
the next response. This is one complete valid response:

```bash
true
```

If the task is complete, put the task-specific submission action inside that
single block.

Before sending the corrected response, check the entire response: it contains
exactly one bash block, with both fences on their own lines. Submit that step
and wait for the environment result. Base subsequent conclusions on actual
observations, not on what the rejected commands would have returned.
"""

_PERMANENT_PROVIDER_ERROR_MARKERS = (
    "authentication failed",
    "billing hard limit",
    "credit balance",
    "insufficient balance",
    "insufficient credits",
    "insufficient_quota",
    "invalid api key",
    "invalid_api_key",
    "quota exceeded",
    "refresh_token_reused",
    "refresh token was already used",
    "token_expired",
    "unauthorized",
)


def import_minisweagent() -> Any:
    """Lazy import mini-swe-agent 1.17.5 classes.

    Returns a 3-tuple: (DefaultAgent, LitellmModel, DockerEnvironment).
    """
    try:
        from minisweagent.agents.default import DefaultAgent  # type: ignore[import-untyped]
        from minisweagent.models.litellm_model import LitellmModel  # type: ignore[import-untyped]
        from minisweagent.environments.docker import DockerEnvironment  # type: ignore[import-untyped]

        return DefaultAgent, LitellmModel, DockerEnvironment  # type: ignore[return-value]
    except ImportError as exc:
        raise FatalError(
            f"mini-swe-agent is not installed. "
            f"Please install it: pip install mini-swe-agent{_MINI_SWE_AGENT_VERSION}"
        ) from exc


def _infer_litellm_prefix(model_name: str, api_base: str) -> str:
    """Infer litellm provider prefix from api_base when user didn't provide one.

    Litellm requires provider-prefixed model names (e.g. ``openai/gpt-4``).
    If ``model_name`` already contains a ``/``, it is returned unchanged.
    Otherwise the prefix is guessed from the api_base domain so that users
    can keep config clean (``deepseek-v4-flash`` instead of
    ``deepseek/deepseek-v4-flash``).

    Args:
        model_name: Raw model name from config (may already contain ``/``).
        api_base: API base URL from config.

    Returns:
        Litellm-compatible model name.
    """
    if "/" in model_name:
        return model_name

    domain = urllib.parse.urlparse(api_base).netloc.lower()

    if "deepseek" in domain:
        return f"deepseek/{model_name}"
    if "openai" in domain:
        return f"openai/{model_name}"
    if "anthropic" in domain:
        return f"anthropic/{model_name}"
    if "kimi.com" in domain:
        return f"anthropic/{model_name}"

    logger.warning(
        "Could not infer litellm provider prefix for api_base=%s. "
        "If the call fails with 'Provider NOT provided', set the full "
        "litellm model name in config (e.g. 'provider/model-name').",
        api_base,
    )
    return model_name


def build_model(
    LitellmModel: type,
    model_name: str,
    api_key: str,
    api_base: str,
    temperature: float | None = None,
    thinking: str | None = None,
    reasoning_effort: str | None = None,
) -> Any:
    """Build a LitellmModel with provider-prefixed model name.

    ``LitellmModel`` is passed as an explicit argument (rather than
    imported inside this function) so that tests which patch
    ``import_minisweagent`` can inject a mock without also patching
    ``_deps`` internals.

    Args:
        LitellmModel: The LitellmModel class.
        model_name: Model identifier. If it does not contain a ``/`` the
            prefix is inferred from ``api_base``.
        api_key: API key for the LLM provider.
        api_base: Provider base URL.
        reasoning_effort: Explicit DeepSeek thinking effort. Sent in the
            provider body to avoid older LiteLLM mappings dropping the level.

    Returns:
        A ``LitellmModel`` instance.
    """
    prefixed = _infer_litellm_prefix(model_name, api_base)
    logger.info("Building LitellmModel: resolved_name=%s", prefixed)

    model_kwargs = {"api_key": api_key, "api_base": api_base}
    if temperature is not None and thinking != "enabled":
        model_kwargs["temperature"] = temperature
    if thinking is not None:
        if thinking not in {"enabled", "disabled"}:
            raise ValueError("thinking must be enabled, disabled, or omitted")
        model_kwargs["extra_body"] = {"thinking": {"type": thinking}}
    if reasoning_effort is not None:
        if reasoning_effort not in {"low", "high", "max"}:
            raise ValueError("reasoning_effort must be low, high, max, or omitted")
        if thinking != "enabled":
            raise ValueError("explicit reasoning_effort requires thinking enabled")
        if not prefixed.startswith("deepseek/"):
            raise ValueError("this reasoning_effort adapter is for DeepSeek only")
        model_kwargs["extra_body"]["reasoning_effort"] = reasoning_effort

    return LitellmModel(
        model_name=prefixed,
        model_kwargs=model_kwargs,
        cost_tracking="ignore_errors",
    )


def build_default_agent(
    DefaultAgent: type,
    model: Any,
    environment: Any,
    *,
    system_template: str,
    step_limit: int | None,
    cost_limit: float | None = None,
    instance_template: str | None = None,
    action_protocol: str = DEFAULT_ACTION_PROTOCOL,
    submission_validator: Callable[[str], Any] | None = None,
    submission_error_feedback: Callable[[str], str] | None = None,
) -> Any:
    """Build a DefaultAgent with explicit config kwargs.

    mini-swe-agent 1.17.5 signature::

        DefaultAgent(model, env, *, config_class=AgentConfig, **kwargs)

    We append the shared parser-exact action protocol to the phase system
    template, then pass the config fields (``system_template``,
    ``instance_template``, ``step_limit``, ``cost_limit``) plus the shared
    parser-exact ``format_error_template`` as keyword arguments and let
    DefaultAgent forward them to its internal ``AgentConfig``. ``DefaultAgent``
    is passed as an explicit argument so that tests can inject a mock class
    without patching ``_deps`` internals.

    Task injection follows the official ``minisweagent/config/extra/swebench.yaml``
    pattern: the ``instance_template`` contains a literal ``{{task}}``
    placeholder, and the task string is supplied at call time via
    ``agent.run(task=<issue_description>)``. mini-swe-agent's
    ``DefaultAgent.run`` puts ``task`` into ``extra_template_vars`` and
    renders the template with Jinja2's ``StrictUndefined`` — variable
    substitution is a single, non-recursive pass, so any Jinja-looking
    fragments inside the task content (``{{var}}``, ``{%s ...%}``, regex
    backrefs, Windows paths) are inserted verbatim and never re-parsed as
    template syntax. Earlier revisions of this function tried to pre-render
    ``{{task}}`` here, which inlined the task into the template *source*
    and triggered ``TemplateSyntaxError`` / ``UndefinedError`` on the
    second render pass — that crash took out 7 of 450 instances in batch
    ``run4-full-500`` before being diagnosed.

    Args:
        DefaultAgent: The DefaultAgent class.
        model: A model instance (e.g. ``LitellmModel``).
        environment: Tool execution environment.
        system_template: System prompt text.
        step_limit: Maximum number of agent steps.
        cost_limit: Optional cost limit.
        instance_template: Optional first-user-message template. Should
            contain a literal ``{{task}}`` placeholder. When omitted,
            mini-swe-agent falls back to its built-in default template.

    Returns:
        A ``DefaultAgent`` instance. Call ``agent.run(task=<issue>)`` to
        inject the task.
    """
    kwargs: dict[str, Any] = {
        "system_template": (
            f"{system_template.rstrip()}\n\n{action_protocol}"
        ),
        "format_error_template": DEFAULT_FORMAT_ERROR_TEMPLATE,
    }
    if step_limit is not None:
        kwargs["step_limit"] = step_limit
    if cost_limit is not None:
        kwargs["cost_limit"] = cost_limit

    if instance_template is not None:
        kwargs["instance_template"] = instance_template

    if submission_validator is not None:
        from minisweagent.agents.default import FormatError

        class ValidatedSubmissionAgent(DefaultAgent):
            def has_finished(self, output):
                lines = output.get("output", "").lstrip().splitlines(keepends=True)
                if (lines and lines[0].strip() in {
                    "MINI_SWE_AGENT_FINAL_OUTPUT", "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
                } and output.get("returncode", 0) == 0):
                    payload = "".join(lines[1:])
                    # Preserve exact observed output before Host validation.
                    self.add_message("user", "Host observed submission stdout:\n" + output.get("output", ""))
                    try:
                        submission_validator(payload)
                    except ValueError as exc:
                        if submission_error_feedback is not None:
                            raise FormatError(submission_error_feedback(str(exc))) from exc
                        raise FormatError(
                            f"Host rejected the submission: {exc}\n"
                            "The command executed, but the task is not complete. "
                            "Review the task output contract and submit a complete corrected payload "
                            "using one bash block. Prepare the payload before printing the completion "
                            "marker, then emit its contents after the marker. "
                            "Earlier observations remain available; the Host has not changed your output."
                        ) from exc
                return super().has_finished(output)

        DefaultAgent = ValidatedSubmissionAgent
    return DefaultAgent(model, environment, **kwargs)


def raise_for_permanent_provider_error(
    exception_name: str,
    exception_message: str,
) -> None:
    """Keep permanent provider failures out of scored agent outcomes.

    ``LimitsExceeded`` is mini-swe-agent's own step/cost budget signal and is
    deliberately excluded: that is attributable to the agent and may be
    retried and scored unresolved. Provider authentication, billing, and hard
    quota failures cannot be repaired by rerunning an instance.
    """
    # mini-swe-agent returns the submitted artifact as ``exception_message``
    # for a successful ``Submitted`` exit.  That artifact can legitimately
    # mention application concepts such as ``web.unauthorized``; it is not a
    # provider exception and must never be classified from content markers.
    if exception_name in {"Submitted", "LimitsExceeded"}:
        return
    normalized = f"{exception_name}: {exception_message}".lower()
    if any(marker in normalized for marker in _PERMANENT_PROVIDER_ERROR_MARKERS):
        raise PermanentProviderError(
            "Permanent model-provider failure; refusing to score this as an "
            f"agent outcome (exit_status={exception_name})."
        )


def extract_last_assistant(messages: list[dict[str, Any]]) -> str:
    """Extract the content of the last assistant message.

    mini-swe-agent 1.17.5's ``DefaultAgent.run()`` returns
    ``(exception_name, exception_message)`` rather than the generated text.
    The actual output is stored in the conversation history as the last
    message whose ``role`` is ``"assistant"``.

    Args:
        messages: The agent's message history.

    Returns:
        The assistant message content, or an empty string if none found.
    """
    for msg in reversed(messages):
        if msg.get("role") == "assistant":
            return msg.get("content", "")
    return ""
