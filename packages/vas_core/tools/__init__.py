"""Tools package exports."""

from vas_core.tools.builtin import register_builtin_tools, safe_eval_arithmetic
from vas_core.tools.executor import (
    ToolCallOutcome,
    ToolExecutor,
    ToolLoopResult,
    get_tool_registry,
)
from vas_core.tools.mcp import (
    AllowlistedRestAdapter,
    MCPClientRegistry,
    MCPServerConfig,
    RestOperationSpec,
    VasMCPServerFacade,
)
from vas_core.tools.registry import ToolExecutionContext, ToolRegistry, ToolSpec

__all__ = [
    "register_builtin_tools",
    "safe_eval_arithmetic",
    "ToolCallOutcome",
    "ToolExecutor",
    "ToolLoopResult",
    "get_tool_registry",
    "AllowlistedRestAdapter",
    "VasMCPServerFacade",
    "MCPClientRegistry",
    "MCPServerConfig",
    "RestOperationSpec",
    "ToolExecutionContext",
    "ToolRegistry",
    "ToolSpec",
]
