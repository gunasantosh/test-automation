import logging
from typing import Optional, Dict


from src.agent.agentq import AgentQ
from src.agent.fs_agent.fs_tools import tools
from src.agent.fs_agent.prompt import agent_prompt
log = logging.getLogger(__name__)

class FsAgent(AgentQ):

    def __init__(self):
        super().__init__(agent_prompt=agent_prompt, tools=tools)

    def get_code_imports(self):
        return "from src.agent.fs_agent.fs_tools import *"

    def do(self, task: str, force_regenerate: bool = False, additional_args: Optional[Dict] = None) -> any:
        log.debug(f"Running task: {task}")
        return super().do(task= task, force_regenerate=force_regenerate)
