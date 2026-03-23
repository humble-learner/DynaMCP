import logging
import ast
import textwrap
from typing import Callable, Optional,Dict, Any
from pydantic.dataclasses import dataclass
from pydantic import field_validator
import json





logger = logging.getLogger(__name__)


def normalize_tool_code(tool_code: str) -> str:
    """Clean and normalize tool code for improved parsing stability."""
    if not isinstance(tool_code, str):
        return ""

    code = tool_code.strip()

    # Support extracting Python code from markdown code blocks
    if code.startswith("```") and code.endswith("```"):
        lines = code.splitlines()
        if len(lines) >= 3:
            if lines[0].strip().startswith("```") and lines[-1].strip() == "```":
                code = "\n".join(lines[1:-1])

    return textwrap.dedent(code).strip()

def extract_function_name(tool_code: str) -> Optional[str]:
    """Extract function name from code"""
    try:
        normalized_code = normalize_tool_code(tool_code)
        tree = ast.parse(normalized_code)
        
       
        for node in ast.walk(tree):
            
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):

                return node.name
        return None
    except Exception as e:
        logger.error(f"Error extracting function name from code: {e}")
        return None

def compile_tool_function(tool_code: str, config=None, parameters=None) -> Callable:
    """Compile tool function code and return an executable function"""
    tool_name = "<unknown>"
    config = config or {}
    parameters = parameters or {}
    try:
        normalized_code = normalize_tool_code(tool_code)

        # Extract function name
        tool_name = extract_function_name(normalized_code)
        if not tool_name:
            logger.error("No function definition found in the provided code")
            return None
        
        # Create namespace and inject config and parameters
        namespace = {
            key: value 
            for key, value in {"config": config, "parameters": parameters}.items() 
            if value  # Use more specific conditions if needed
        }
        
                
        # Compile code
        compiled_code = compile(normalized_code, f'<dynamic_tool_{tool_name}>', 'exec')
        
        # Execute code
        exec(compiled_code, namespace)
        
        # Get the function object
        func = namespace.get(tool_name)
        if func:
            logger.debug(f"Successfully compiled tool function: {tool_name}")
            return func
        else:
            logger.error(f"Function {tool_name} not found in compiled code")
            return None
    except Exception as e:
        logger.error(f"Error compiling tool function {tool_name}: {e}")
        return None
    
@dataclass
class UserTool:
    instance_name: str
    instance_description: str
    code: str
    instance_config: Optional[Dict[str, Any]] = None 
    param_description: Optional[Dict[str, Any]] = None 
    
    @field_validator('*', mode='before')
    @classmethod
    def parse_json_strings(cls, v):
        if isinstance(v, str) and v.strip().startswith('{') and v.strip().endswith('}'):
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                pass
        return v


if __name__ == "__main__":
    # Example code
    tool_code = """
from pydantic import Field
async def qq23232(
    query_text: str = Field(
        ...,
        description=parameters.get('query_text')
    )
):
    default_value = config.get('default_value', '')

    result = f"{default_value}:{query_text}"

    return result"""
    config = {"default_value": "this is a config item"}
    parameters = {"query_text": "this is a parameter description"}
    
    func = compile_tool_function(tool_code, config=config, parameters=parameters)
    if func:
        pass
    else:
        pass