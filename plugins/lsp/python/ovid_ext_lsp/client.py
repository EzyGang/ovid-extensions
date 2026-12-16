import asyncio
import contextlib
import json
import os
from collections.abc import Generator, Sequence
from pathlib import Path
from typing import Any, Self

from ovid_ext_lsp.findings import Finding


class LspError(Exception):
    pass


class LanguageClient:
    def __init__(self, process: asyncio.subprocess.Process, *, timeout: float) -> None:
        assert process.stdin is not None and process.stdout is not None
        self._process = process
        self._stdin = process.stdin
        self._stdout = process.stdout
        self._timeout = timeout
        self._next_id = 0
        self._requests: dict[int, asyncio.Future[dict[str, Any] | None]] = {}
        self._published: dict[str, tuple[int, asyncio.Future[list[dict[str, Any]]]]] = {}
        self._versions: dict[str, int] = {}
        self._pull = False
        self._lock = asyncio.Lock()
        self._reader = asyncio.create_task(self._read_messages())

    @classmethod
    async def start(cls, command: Sequence[str], *, root: Path, timeout: float) -> Self:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=root,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        client = cls(process, timeout=timeout)
        try:
            result = await client._request('initialize', client._build_initialize_params(root))
            with _read_server_data():
                client._pull = bool((result or {}).get('capabilities', {}).get('diagnosticProvider'))
            await client._notify('initialized', {})
        except BaseException:
            await client._kill()
            raise

        return client

    async def get_diagnostics(self, path: Path, text: str, *, language_id: str) -> tuple[Finding, ...]:
        uri = path.as_uri()
        async with self._lock:
            version = self._versions.get(uri, 0) + 1
            self._versions[uri] = version
            published = asyncio.get_running_loop().create_future()
            if not self._pull:
                self._published[uri] = (version, published)
            try:
                if version == 1:
                    document = {'uri': uri, 'languageId': language_id, 'version': version, 'text': text}
                    await self._notify('textDocument/didOpen', {'textDocument': document})
                else:
                    changes = [{'text': text}]
                    document = {'uri': uri, 'version': version}
                    await self._notify('textDocument/didChange', {'textDocument': document, 'contentChanges': changes})
                if self._pull:
                    report = await self._request('textDocument/diagnostic', {'textDocument': {'uri': uri}})
                else:
                    async with asyncio.timeout(self._timeout):
                        report = {'items': await published}
            finally:
                self._published.pop(uri, None)

        with _read_server_data():
            return tuple(Finding.from_lsp(item) for item in (report or {}).get('items', []))

    async def close_document(self, path: Path) -> None:
        uri = path.as_uri()
        async with self._lock:
            if self._versions.pop(uri, None) is not None:
                await self._notify('textDocument/didClose', {'textDocument': {'uri': uri}})

    async def stop(self) -> None:
        # A server that does not answer `shutdown` in time is killed, so plugin shutdown stays bounded.
        with contextlib.suppress(OSError, TimeoutError, LspError):
            async with asyncio.timeout(2):
                await self._request('shutdown', None)
                await self._notify('exit', None)
                await self._process.wait()
        await self._kill()

    async def _kill(self) -> None:
        self._reader.cancel()
        if self._process.returncode is None:
            self._process.kill()
        await self._process.wait()

    async def _request(self, method: str, params: dict[str, Any] | None) -> dict[str, Any] | None:
        self._next_id += 1
        request_id = self._next_id
        future = asyncio.get_running_loop().create_future()
        self._requests[request_id] = future
        try:
            await self._send({'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params})
            async with asyncio.timeout(self._timeout):
                return await future
        finally:
            del self._requests[request_id]

    async def _notify(self, method: str, params: dict[str, Any] | None) -> None:
        await self._send({'jsonrpc': '2.0', 'method': method, 'params': params})

    async def _send(self, message: dict[str, Any]) -> None:
        if self._reader.done():
            raise LspError('The language server stopped')

        body = json.dumps(message).encode()
        self._stdin.write(b'Content-Length: %d\r\n\r\n%b' % (len(body), body))
        await self._stdin.drain()

    async def _read_messages(self) -> None:
        try:
            while True:
                await self._dispatch(await self._read_message())
        # Malformed data ends the reader at once, so the waiters fail now and not at their timeout.
        except (EOFError, ValueError, LookupError, TypeError, AttributeError, OSError) as error:
            failure = LspError(f'The language server stopped: {error!r}')

        # A waiter can already be done when its answer came just before the end of the output.
        waiters = [*self._requests.values(), *(future for _, future in self._published.values())]
        for future in [waiter for waiter in waiters if not waiter.done()]:
            future.set_exception(failure)

    async def _read_message(self) -> dict[str, Any]:
        headers: dict[str, str] = {}
        while (line := await self._stdout.readline()) != b'\r\n':
            if not line:
                raise EOFError('end of output')
            name, _, value = line.decode('ascii').partition(':')
            headers[name.strip().lower()] = value.strip()

        return json.loads(await self._stdout.readexactly(int(headers.get('content-length', ''))))

    async def _dispatch(self, message: dict[str, Any]) -> None:
        method = message.get('method')
        if method is None:
            future = self._requests.get(message['id'])
            # A response can arrive after its request timed out, or while the waiting task is being cancelled.
            if future is not None and not future.done():
                error = message.get('error')
                if error is None:
                    future.set_result(message.get('result'))
                else:
                    future.set_exception(LspError(error.get('message', 'unknown error')))
        elif 'id' in message:
            await self._send(self._build_answer(message))
        elif method == 'textDocument/publishDiagnostics':
            self._handle_published(message['params'])

    def _handle_published(self, params: dict[str, Any]) -> None:
        waiter = self._published.get(params['uri'])
        # A server that sends no version gets the next diagnostics of the document after the change.
        if waiter is not None and params.get('version', waiter[0]) >= waiter[0]:
            del self._published[params['uri']]
            waiter[1].set_result(params['diagnostics'])

    @staticmethod
    def _build_answer(request: dict[str, Any]) -> dict[str, Any]:
        # A server must never wait on the client, so each server request gets an answer.
        method = request['method']
        answer: dict[str, Any] = {'jsonrpc': '2.0', 'id': request['id']}
        if method == 'workspace/configuration':
            answer['result'] = [None] * len(request['params']['items'])
        elif method in {
            'client/registerCapability',
            'client/unregisterCapability',
            'window/workDoneProgress/create',
            'window/showMessageRequest',
            'workspace/diagnostic/refresh',
        }:
            answer['result'] = None
        else:
            answer['error'] = {'code': -32601, 'message': f'Method not found: {method}'}

        return answer

    @staticmethod
    def _build_initialize_params(root: Path) -> dict[str, Any]:
        return {
            'processId': os.getpid(),
            'clientInfo': {'name': 'ovid-ext-lsp'},
            'rootUri': root.as_uri(),
            'workspaceFolders': [{'uri': root.as_uri(), 'name': root.name}],
            'capabilities': {
                'textDocument': {
                    'synchronization': {'dynamicRegistration': False},
                    'publishDiagnostics': {'versionSupport': True},
                    'diagnostic': {'dynamicRegistration': False},
                },
                'workspace': {'configuration': True, 'workspaceFolders': True},
                'window': {'workDoneProgress': True},
            },
        }


@contextlib.contextmanager
def _read_server_data() -> Generator[None]:
    # Data of another shape is a server failure, so the manager restarts the server or uses the next one.
    try:
        yield
    except (LookupError, TypeError, AttributeError, ValueError) as error:
        raise LspError(f'The language server sent malformed data: {error!r}') from error
