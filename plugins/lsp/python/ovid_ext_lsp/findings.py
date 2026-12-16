from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Self


@dataclass(frozen=True, slots=True)
class Finding:
    line: int
    column: int
    severity: int
    code: str | None
    message: str

    @classmethod
    def from_lsp(cls, diagnostic: dict[str, Any]) -> Self:
        start = diagnostic['range']['start']
        code = diagnostic.get('code')
        # The LSP specification lets the client choose a missing severity. Error keeps such a finding visible.
        severity = diagnostic.get('severity', 1)
        if severity not in {1, 2, 3, 4}:
            raise ValueError(f'unknown severity {severity!r}')

        return cls(
            line=start['line'] + 1,
            column=start['character'] + 1,
            severity=severity,
            code=None if code is None else str(code),
            message=' '.join(diagnostic['message'].split()),
        )


@dataclass(frozen=True, slots=True)
class Verdict:
    server: str
    findings: tuple[Finding, ...]


def find_new_findings(
    baseline: Sequence[Finding],
    current: Sequence[Finding],
    *,
    min_severity: Literal['error', 'warning'],
) -> list[Finding]:
    # Positions are not part of the key, so a finding that only moved to another line is not new.
    known = Counter((finding.severity, finding.code, finding.message) for finding in baseline)
    highest = ('error', 'warning').index(min_severity) + 1
    new: list[Finding] = []
    for finding in current:
        key = (finding.severity, finding.code, finding.message)
        if known[key] > 0:
            known[key] -= 1
        elif finding.severity <= highest:
            new.append(finding)

    return new


def render_findings(path: str, findings: Sequence[Finding], *, server: str, limit: int) -> str:
    ordered = sorted(findings, key=lambda item: (item.line, item.column))
    severities = ('error', 'warning', 'information', 'hint')
    lines = [
        f'{path}:{finding.line}:{finding.column}: {severities[finding.severity - 1]}'
        f'{f"[{finding.code}]" if finding.code else ""} {finding.message} ({server})'
        for finding in ordered[:limit]
    ]
    if len(ordered) > limit:
        lines.append(f'{len(ordered) - limit} more findings in {path} are not shown.')

    return '\n'.join(lines)
