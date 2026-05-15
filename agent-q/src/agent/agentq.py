import os
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any

from strands import Agent, tool
from definitions import root_dir
from src.agent.code_store import task_code_exists, get_task_code, save_code, add_to_store
import logging

from src.agent.prompt import system_prompt

logging.basicConfig(filename=os.path.join(root_dir,'ai_agent.log'), level=logging.DEBUG)
log = logging.getLogger(__name__)

WINDOWS_LINE_ENDING = b'\r\n'
UNIX_LINE_ENDING = b'\n'
TEMP_FILE_NAME = "temp.py"
CODE_STORE_FOLDER = "code_store"


@tool
def save_code_to_file(code_snippet: str) -> str:
    """
    Save LLM-generated code into a specified file.

    Args:
        code_snippet: The code to be saved into the file. This should be a valid string containing Python code.

    Returns:
        str: A confirmation message if the code is successfully saved, or an error message if something goes wrong.
    """
    code_as_bytes = code_snippet.encode("utf-8")
    store_folder = os.path.join(root_dir, CODE_STORE_FOLDER)
    if not os.path.exists(store_folder):
        os.makedirs(store_folder)
    code_file_name = os.path.join(store_folder, TEMP_FILE_NAME)
    try:
        if os.path.exists(code_file_name):
            os.remove(code_file_name)
        with open(f"{code_file_name}", "wb") as file:
            file.write(code_as_bytes.replace(UNIX_LINE_ENDING, WINDOWS_LINE_ENDING))
        log.debug(f"Code successfully saved to {code_file_name}")
        return f"Code successfully saved to {code_file_name}"
    except Exception as e:
        return f"Failed to save code: {e}"


class AgentQ(ABC):
    """
    Abstract class for the AI agent. Extend the class to create a new agent with specific tools and prompts.

    """
    def __init__(self, agent_prompt: str, tools=None, enable_code_store: bool = True):
        if tools is None:
            tools = []
        self.agent: Agent = None
        self.enable_code_store = enable_code_store
        prompt_prefix = system_prompt if enable_code_store else self._without_code_store_rules(system_prompt)
        self.system_prompt = prompt_prefix + "\n" + agent_prompt
        self.tools = list(tools)

    @staticmethod
    def _without_code_store_rules(prompt: str) -> str:
        prompt = prompt.replace(
            "Generate Python code snippets for testing software. \nThe generated code will be reusable and should include all the necessary steps for performing the task.\n",
            "Execute the requested testing task using the available tools and return only the concise result needed by the caller.\n",
        )
        prompt = prompt.replace(
            '- **Saving Code:** After successfully running the test, always save the generated Python code for all your actions \n'
            '    using the `"save_code_to_file"` tool.\n',
            ""
        )
        prompt = prompt.replace(
            "- **Code Reusability:** Ensure that the code can be reused for similar tasks. Do not keep input values hardcoded in the code.\n",
            ""
        )
        prompt = prompt.replace(
            "Before returning the final response, verify that the generated code runs successfully.\n",
            "Return short, direct results. Do not include Python code snippets, markdown tables, or long explanations unless explicitly requested.\n",
        )
        return prompt

    @abstractmethod
    def get_code_imports(self):
        """
        Get the imports needed for the code snippet.
        :return:
        """
        return ""

    def init_agent(self):
        if self.enable_code_store:
            self.tools.append(save_code_to_file)
        self.agent = Agent(
            tools=self.tools,
            system_prompt=self.system_prompt
        )

    def do(self, task: str, force_regenerate: bool = False, additional_args: Optional[Dict] = None) -> any:
        result = self.do_with_result(task=task, force_regenerate=force_regenerate, additional_args=additional_args)
        return result["output"]

    def do_with_result(self, task: str, force_regenerate: bool = False, additional_args: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Perform the task. If the task is already saved in the code store, use the saved code.

        :param task: task to perform
        :param force_regenerate: force the agent to regenerate the code
        :param additional_args: additional arguments for the task
        :return: result of the task
        """
        if not force_regenerate and task_code_exists(task):
            python_code_snippet = get_task_code(task)
            output = self.__perform_code(python_code_snippet)
            return {
                "output": output,
                "agent_result": None,
                "from_code_store": True,
            }
        prompt = self.system_prompt + "\n" + task
        if additional_args:
            prompt += "\nAdditional Context:\n" + str(additional_args)

        agent_result = self.agent(prompt)
        if self.enable_code_store:
            code_identifier = save_code()
            if code_identifier:
                add_to_store(code_identifier, task)

        output = agent_result.message if hasattr(agent_result, 'message') else agent_result
        return {
            "output": output,
            "agent_result": agent_result,
            "from_code_store": False,
        }

    def __perform_code(self, code: str) -> any:
        """
        Perform the code snippet.
        :param code:
        :return: result of the code snippet
        """
        code = self.get_code_imports() + "\r\n\r\n" + code
        log.debug(f"Performing code snippet:\n {code}")
        local_vars = {}
        exec(code, local_vars)
        if "result" in local_vars:
            return local_vars["result"]
        else:
            return list(local_vars.values())[-1]
