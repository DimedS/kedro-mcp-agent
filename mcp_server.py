# mcp_server.py

from pathlib import Path
from dotenv import load_dotenv
from fastmcp import FastMCP
from kedro.framework.session import KedroSession
from kedro.framework.startup import bootstrap_project
from kedro.framework.project import pipelines

# Load environment variables
load_dotenv()

# Bootstrap the Kedro project
project_path = Path(__file__).parent
bootstrap_project(project_path)

mcp = FastMCP("kedro-mcp")



@mcp.tool
def list_pipelines() -> list[dict]:
    """Return all Kedro pipelines with descriptions."""
    import importlib
    from kedro.framework.project import pipelines
    
    result = []
    for name, pipeline_obj in pipelines.items():
        description = "No description available"
        
        # Skip __default__ as it's auto-generated
        if name != "__default__":
            try:
                # Import the pipeline module dynamically
                module = importlib.import_module(f"spaceflights.pipelines.{name}.pipeline")
                
                # Get the create_pipeline function
                if hasattr(module, 'create_pipeline'):
                    create_fn = getattr(module, 'create_pipeline')
                    # Extract docstring (first paragraph only)
                    if create_fn.__doc__:
                        description = create_fn.__doc__.strip().split('\n\n')[0].replace('\n', ' ')
            except (ImportError, AttributeError):
                pass
        else:
            description = "Default pipeline combining all other pipelines"
        
        result.append({
            "name": name,
            "description": description,
            "nodes_count": len(pipeline_obj.nodes)
        })
    
    return result

@mcp.tool
def run_pipeline(pipeline_name: str) -> dict:
    """Run a Kedro pipeline synchronously."""
    import logging
    import sys
    
    # Temporarily suppress stdout logging to avoid breaking MCP stdio protocol
    old_stdout = sys.stdout
    sys.stdout = sys.stderr
    
    try:
        with KedroSession.create() as session:
            session.run(pipeline_name=pipeline_name)
        return {"status": "done", "pipeline": pipeline_name}
    finally:
        sys.stdout = old_stdout

if __name__ == "__main__":
    mcp.run() 