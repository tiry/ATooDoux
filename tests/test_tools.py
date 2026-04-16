"""Tests for MCP-ready tool definitions."""

from pydantic import BaseModel

from agenttoodoux.tools import SYSTEM_PROMPT, TOOL_DEFINITIONS, ToolDef


class TestToolDefinitions:
    """Tests for the tool registry."""

    def test_tool_definitions_is_list(self) -> None:
        """TOOL_DEFINITIONS is a non-empty list."""
        assert isinstance(TOOL_DEFINITIONS, list)
        assert len(TOOL_DEFINITIONS) >= 12

    def test_all_entries_are_tool_defs(self) -> None:
        """Every entry is a ToolDef instance."""
        for tool in TOOL_DEFINITIONS:
            assert isinstance(tool, ToolDef)

    def test_all_input_schemas_are_pydantic(self) -> None:
        """Every tool's input_schema is a Pydantic BaseModel subclass."""
        for tool in TOOL_DEFINITIONS:
            assert issubclass(tool.input_schema, BaseModel), (
                f"Tool {tool.name} has invalid input_schema"
            )

    def test_unique_tool_names(self) -> None:
        """All tool names are unique."""
        names = [t.name for t in TOOL_DEFINITIONS]
        assert len(names) == len(set(names))

    def test_all_tools_have_descriptions(self) -> None:
        """Every tool has a non-empty description."""
        for tool in TOOL_DEFINITIONS:
            assert len(tool.description) > 10, f"Tool {tool.name} has short description"

    def test_system_prompt_is_non_empty(self) -> None:
        """SYSTEM_PROMPT is a substantial string."""
        assert isinstance(SYSTEM_PROMPT, str)
        assert len(SYSTEM_PROMPT) > 100

    def test_input_schemas_instantiate(self) -> None:
        """Input schemas can be instantiated with required fields."""
        for tool in TOOL_DEFINITIONS:
            schema = tool.input_schema
            # Get required fields
            required = {name for name, field in schema.model_fields.items() if field.is_required()}
            # Build minimal kwargs
            kwargs = {name: "test-value" for name in required}
            # Should not raise
            instance = schema(**kwargs)
            assert instance is not None
