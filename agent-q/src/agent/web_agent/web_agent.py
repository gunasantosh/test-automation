import logging
import re
from typing import Optional, Dict

from playwright.sync_api import Page

from src.agent.agentq import AgentQ
from src.agent.web_agent import web_tools
from src.agent.web_agent.prompt import agent_prompt
from src.agent.web_agent.web_tools import get_page_html, tools, get_aria_snapshot

log = logging.getLogger(__name__)

NAVIGATION_ONLY_PATTERN = re.compile(r"^\s*(open|go to|goto|navigate to)\s+https?://", re.IGNORECASE)

class WebAgent(AgentQ):
    """
    Agent for web automation tasks using Playwright based tools.
    """

    def __init__(self, page: Page, enable_code_store: bool = True):
        """
        :param page: Playwright page object
        """
        super().__init__(agent_prompt=agent_prompt, tools=tools, enable_code_store=enable_code_store)
        self.page = page

    def get_code_imports(self):
        return "from src.agent.web_agent.web_tools import *"

    def do(self, task: str, force_regenerate: bool = False, additional_args: Optional[Dict] = None) -> any:
        result = self.do_with_result(task=task, force_regenerate=force_regenerate, additional_args=additional_args)
        return result["output"]

    def do_with_result(self, task: str, force_regenerate: bool = False, additional_args: Optional[Dict] = None) -> dict:
        """
        Perform the web automation task. If the task is already saved in the code store, use the saved code.
        :param task:
        :param force_regenerate:
        :param additional_args:
        :return:
        """
        log.debug(f"Running task: {task}")
        web_tools.ctx = {"page": self.page}
        additional_args = additional_args or {}
        if not NAVIGATION_ONLY_PATTERN.match(task):
            additional_args["HTML snapshot"] = get_page_html()
        # additional_args["ARIA snapshot"] = get_aria_snapshot()
        return super().do_with_result(task=task, force_regenerate=force_regenerate, additional_args=additional_args)
