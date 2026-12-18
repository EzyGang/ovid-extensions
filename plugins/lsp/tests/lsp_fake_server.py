"""Run a fake language server over stdio for the `lsp` plugin tests.

A document line with `ERROR:<code>:<message>`, `WARNING:<code>:<message>` or `HINT:<code>:<message>` gives one
diagnostic with that severity. The modes:

- `push` sends `textDocument/publishDiagnostics` after each change.
- `pull` announces `diagnosticProvider` and answers `textDocument/diagnostic`.
- `reject` announces `diagnosticProvider` and answers `textDocument/diagnostic` with an error.
- `hang` answers `initialize` and nothing else.
- `crash` logs its start and exits before it reads a message.
- `version`, `version-text` and `version-hang` print `fake-ls 1.2.3`, print no version, or never end.

Before it answers `initialize`, the server sends four requests and waits for their answers.
`--log` appends a start line and each received message as one JSON line. `--delay` delays each diagnostics answer,
`--first-delay` only the first one. `--crash-once` exits at the first diagnostics request when its marker file is
missing, and makes the marker. `--malformed` sends diagnostics without a range (`range`) or with an unknown severity
(`severity`), a message that is a JSON list (`list`), or a published version that is not a number (`version`).
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, BinaryIO


SEVERITIES = {'ERROR': 1, 'WARNING': 2, 'HINT': 4}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('mode')
    parser.add_argument('--delay', type=float, default=0.0)
    parser.add_argument('--first-delay', type=float, default=0.0)
    parser.add_argument('--log', type=Path)
    parser.add_argument('--crash-once', type=Path)
    parser.add_argument('--malformed', choices=['range', 'severity', 'list', 'version'])
    options = parser.parse_args()
    if options.mode == 'version':
        print('fake-ls 1.2.3 (test build)')
        return
    if options.mode == 'version-text':
        print('fake-ls development build')
        return
    if options.mode == 'version-hang':
        time.sleep(60)

    FakeServer(options).serve()


class FakeServer:
    def __init__(self, options: argparse.Namespace) -> None:
        self.options = options
        self.input: BinaryIO = sys.stdin.buffer
        self.output: BinaryIO = sys.stdout.buffer
        self.documents: dict[str, str] = {}

    def serve(self) -> None:
        self.log({'started': True})
        if self.options.mode == 'crash':
            sys.exit(1)
        while (message := self.read()) is not None:
            self.log(message)
            self.handle(message)

    def handle(self, message: dict[str, Any]) -> None:
        method = message.get('method')
        params = message.get('params') or {}
        if method == 'initialize':
            self.ask_client()
            provider = {'diagnosticProvider': {'interFileDependencies': False}}
            self.answer(message, {'capabilities': provider if self.options.mode in {'pull', 'reject'} else {}})
        elif self.options.mode == 'hang':
            return
        elif method in {'textDocument/didOpen', 'textDocument/didChange'}:
            self.change(params)
        elif method == 'textDocument/didClose':
            self.documents.pop(params['textDocument']['uri'])
        elif method == 'textDocument/diagnostic':
            self.wait_or_crash()
            if self.options.mode == 'reject':
                self.send({'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': -32603, 'message': 'rejected'}})
            else:
                items = self.find_items(params['textDocument']['uri'])
                self.answer(message, {'kind': 'full', 'items': items})
        elif method == 'shutdown':
            self.answer(message, None)
        elif method == 'exit':
            sys.exit(0)

    def change(self, params: dict[str, Any]) -> None:
        document = params['textDocument']
        uri, version = document['uri'], document['version']
        self.documents[uri] = document['text'] if 'text' in document else params['contentChanges'][-1]['text']
        if self.options.mode != 'push':
            return

        self.wait_or_crash()
        if self.options.malformed == 'list':
            self.send([1, 2])
        self.notify('textDocument/publishDiagnostics', {'uri': 'file:///other.py', 'diagnostics': []})
        self.notify('textDocument/publishDiagnostics', {'uri': uri, 'version': version - 1, 'diagnostics': []})
        published = 'two' if self.options.malformed == 'version' else version
        self.notify(
            'textDocument/publishDiagnostics', {'uri': uri, 'version': published, 'diagnostics': self.find_items(uri)}
        )

    def find_items(self, uri: str) -> list[dict[str, Any]]:
        start = {'line': 0, 'character': 0}
        malformed = {
            'range': [{'message': 'no range'}],
            'severity': [{'range': {'start': start, 'end': start}, 'severity': 7, 'message': 'unknown severity'}],
        }
        return malformed.get(self.options.malformed, find_diagnostics(self.documents[uri]))

    def wait_or_crash(self) -> None:
        marker = self.options.crash_once
        if marker is not None and not marker.exists():
            marker.touch()
            sys.exit(1)
        time.sleep(self.options.delay + self.options.first_delay)
        self.options.first_delay = 0.0

    def ask_client(self) -> None:
        self.notify('window/logMessage', {'type': 3, 'message': 'starting'})
        requests = [
            ('workspace/configuration', {'items': [{'section': 'fake'}, {'section': 'other'}]}),
            ('client/registerCapability', {'registrations': []}),
            ('window/workDoneProgress/create', {'token': 'progress'}),
            ('fake/unknown', {}),
        ]
        for number, (method, params) in enumerate(requests, start=1):
            self.send({'jsonrpc': '2.0', 'id': f'server-{number}', 'method': method, 'params': params})
        for _ in requests:
            answer = self.read()
            assert answer is not None
            self.log({'answer': answer})

    def answer(self, request: dict[str, Any], result: dict[str, Any] | None) -> None:
        self.send({'jsonrpc': '2.0', 'id': request['id'], 'result': result})

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self.send({'jsonrpc': '2.0', 'method': method, 'params': params})

    def send(self, message: dict[str, Any] | list[int]) -> None:
        body = json.dumps(message).encode()
        header = f'Content-Length: {len(body)}\r\nContent-Type: application/vscode-jsonrpc; charset=utf-8\r\n\r\n'
        self.output.write(header.encode() + body)
        self.output.flush()

    def read(self) -> dict[str, Any] | None:
        length = 0
        while (line := self.input.readline()) not in {b'\r\n', b''}:
            name, _, value = line.decode().partition(':')
            if name.lower() == 'content-length':
                length = int(value)
        return json.loads(self.input.read(length)) if length else None

    def log(self, message: dict[str, Any]) -> None:
        if self.options.log is not None:
            with self.options.log.open('a', encoding='utf-8') as log:
                log.write(json.dumps(message) + '\n')


def find_diagnostics(text: str) -> list[dict[str, Any]]:
    items = []
    for number, line in enumerate(text.splitlines()):
        for match in re.finditer(r'(ERROR|WARNING|HINT):(\w*):([^;]+)', line):
            start = {'line': number, 'character': match.start()}
            item = {'range': {'start': start, 'end': start}, 'severity': SEVERITIES[match[1]], 'message': match[3]}
            if match[2]:
                item['code'] = match[2]
            items.append(item)
    return items


if __name__ == '__main__':
    main()
