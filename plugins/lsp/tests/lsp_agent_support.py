import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

from ovid_core import AgentFactory, BaseModel, DefaultAgentCompiler
from ovid_core.capabilities import BaseCapability, CapabilityContributions
from ovid_core.config import ModelConfig, OvidConfig
from ovid_core.messages import AgentMessage, ToolReturnPart
from ovid_core.routing import ModelCapabilities, ModelHandle
from ovid_core.tools import BaseTool, ToolExecutionContext, ToolResult
from pydantic import JsonValue
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel


class EditArguments(BaseModel):
    path: str
    text: str


class EditTool(BaseTool[None, EditArguments, ToolResult]):
    """Write a file and report the change like the `ovid_native.files` edit tools."""

    id = 'edit'
    description = 'Write the text of a file.'
    args_type = EditArguments
    result_type = ToolResult

    def __init__(self, root: Path) -> None:
        self._root = root

    async def execute(self, context: ToolExecutionContext[None], arguments: EditArguments) -> ToolResult:
        (self._root / arguments.path).write_text(arguments.text, encoding='utf-8')
        change: dict[str, JsonValue] = {'path': arguments.path, 'operation': 'update', 'destination': None}
        return ToolResult(content=f'Edited {arguments.path}.', metadata={'changes': [change]})


def build_edit_capability(root: Path) -> BaseCapability[None]:
    return BaseCapability[None](id='files', contributions=CapabilityContributions(tools=(EditTool(root),)))


class ScriptedModel:
    """Call the given tools in the first model request, then answer with text."""

    def __init__(self, *calls: tuple[str, dict[str, JsonValue], str]) -> None:
        self._calls = calls

    def _has_tool_calls(self, messages: list[ModelMessage]) -> bool:
        return not any(isinstance(message, ModelResponse) for message in messages)

    def respond(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        if self._has_tool_calls(messages):
            return ModelResponse(parts=[ToolCallPart(name, args, call_id) for name, args, call_id in self._calls])

        return ModelResponse(parts=[TextPart('done')])

    async def stream(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str | DeltaToolCalls]:
        if self._has_tool_calls(messages):
            yield {
                index: DeltaToolCall(name=name, json_args=json.dumps(args), tool_call_id=call_id)
                for index, (name, args, call_id) in enumerate(self._calls)
            }
            return

        yield 'done'


class ScriptedModelFactory:
    def __init__(self, model: ScriptedModel) -> None:
        self._runtime = FunctionModel(function=model.respond, stream_function=model.stream, model_name='scripted')

    async def build(self, *, model_id: str, config: ModelConfig) -> ModelHandle:
        capabilities = ModelCapabilities(
            tools=True, json_schema_output=True, json_object_output=True, image_output=False, thinking=False
        )
        return ModelHandle(
            model_id=model_id,
            model_name='scripted',
            capabilities=capabilities,
            runtime=self._runtime,
            context_window=100_000,
        )


def build_agent_factory(model: ScriptedModel) -> AgentFactory:
    config = OvidConfig.model_validate({'models': {'primary': {'provider': 'test', 'model': 'primary'}}})
    return AgentFactory(config=config, model_factory=ScriptedModelFactory(model), compiler=DefaultAgentCompiler())


def get_tool_returns(messages: Sequence[AgentMessage]) -> list[str]:
    return [str(part.content) for message in messages for part in message.parts if isinstance(part, ToolReturnPart)]
