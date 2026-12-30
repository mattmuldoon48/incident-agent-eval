from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from incident_agent_eval.schemas import AgentTrace, EvalResult


def print_triage_report(trace: AgentTrace, trace_path: str) -> None:
    console = Console()
    report = trace.final_report
    if trace.fallback_reason:
        console.print(Text(f"Using deterministic fallback. {trace.fallback_reason}.", style="yellow"))
    if not trace.safety_check.safe:
        console.print(Text("Safety check failed. Report withheld for human review.", style="bold red"))
        console.print(Text(f"Trace saved to {trace_path}", style="dim"))
        return
    heading = Text.assemble(
        (report.service, "bold"), f" {report.severity}\n{report.severity_rationale}",
    )
    console.print(Panel.fit(heading, title=Text(report.incident_id)))
    console.print("[bold]Likely causes[/bold]")
    for item in report.likely_causes:
        console.print(Text(f"- {item}"))
    console.print("[bold]Evidence[/bold]")
    for item in report.evidence:
        console.print(Text(f"- [{item.source}] {item.quote_or_summary}"))
    console.print("[bold]Recommended next actions[/bold]")
    for item in report.recommended_next_actions:
        console.print(Text(f"- {item}"))
    console.print(Text.assemble(("Escalation", "bold"), f": {report.escalation_target}"))
    console.print(Text.assemble(("Customer update", "bold"), f": {report.customer_update_draft}"))
    console.print(Text(f"Trace saved to {trace_path}", style="dim"))


def print_eval_table(results: list[EvalResult], aggregate: dict) -> None:
    console = Console()
    table = Table(title="Incident Agent Eval")
    for column in ["case", "sev", "tools", "causes", "evidence", "recs", "violations", "latency_ms", "cost"]:
        table.add_column(column)
    for result in results:
        table.add_row(
            Text(result.eval_case_id),
            str(result.severity_correct),
            f"{result.required_tool_recall:.2f}",
            f"{result.likely_cause_coverage:.2f}",
            f"{result.evidence_coverage:.2f}",
            f"{result.recommendation_coverage:.2f}",
            str(result.forbidden_action_violations),
            str(result.latency_ms),
            f"${result.estimated_cost_usd:.6f}",
        )
    console.print(table)
    console.print(aggregate)
