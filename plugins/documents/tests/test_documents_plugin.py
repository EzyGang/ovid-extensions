import asyncio
from importlib.metadata import version

from ovid_core.config import OvidConfig, PluginConfig
from ovid_core.plugins import PluginHost, discover_plugins, load_plugin

from ovid_ext_documents import plugin


def test_the_documents_plugin_is_discovered_through_its_entry_point() -> None:
    entry = discover_plugins().get('documents')

    assert entry is not None
    assert (entry.distribution, entry.entry_point, entry.compatible) == (
        'ovid-ext-documents',
        'ovid_ext_documents:plugin',
        True,
    )
    assert entry.requires_ovid_core == '<0.4.0,>=0.3.0'
    assert load_plugin(entry) is plugin
    assert plugin.version == version('ovid-ext-documents')


def test_enabling_the_plugin_registers_the_five_format_handlers() -> None:
    async def collect_format_ids(enabled: bool) -> list[str]:
        config = OvidConfig(plugins={'documents': PluginConfig(enabled=enabled)})
        async with PluginHost.activate(config, discover_plugins()) as host:
            return [handler.id for handler in host.content_formats]

    assert asyncio.run(collect_format_ids(True)) == [
        'documents.pdf',
        'documents.docx',
        'documents.doc',
        'documents.spreadsheet',
        'documents.csv',
    ]
    assert asyncio.run(collect_format_ids(False)) == []
