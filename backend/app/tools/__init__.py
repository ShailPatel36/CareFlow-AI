from app.tools.base import Tool, ToolContext, ToolRegistry
from app.tools.care import AGENT_TOOLS, TOOLS


def build_registry() -> ToolRegistry:
    return ToolRegistry(TOOLS, AGENT_TOOLS)


__all__ = ["AGENT_TOOLS", "TOOLS", "Tool", "ToolContext", "ToolRegistry", "build_registry"]
