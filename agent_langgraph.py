"""
LangGraph-based MCP Agent - Modern implementation using langchain-mcp-adapters.

Key improvements over agent.py:
- Automatic state management (conversation history)
- Graph-based workflow (easier to extend)
- Native MCP integration via langchain-mcp-adapters
- Better error handling
- Native LangSmith/LangFuse integration
- Streaming support

Requires:
    pip install langchain-mcp-adapters langchain-openai langgraph
"""

import asyncio
from typing import Annotated, TypedDict
from contextlib import AsyncExitStack

from mcp import StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp import ClientSession

from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, END, add_messages
from langchain.agents import create_agent

from dotenv import load_dotenv

load_dotenv()


# Define agent state
class AgentState(TypedDict):
    """State of the agent conversation."""
    messages: Annotated[list, add_messages]
    

class LangGraphMCPAgent:
    """MCP Agent powered by LangGraph."""
    
    def __init__(self, server_script="mcp_server.py", model="gpt-4o-mini"):
        self.server_script = server_script
        self.model = model
        self.exit_stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.mcp_tools = []
        self.agent = None
        
        # Initialize LLM
        self.llm = ChatOpenAI(
            model=self.model,
            temperature=0,
        )
    
    async def connect(self):
        """Start MCP server and create LangGraph agent with MCP tools."""
        # Start MCP server
        params = StdioServerParameters(
            command="python",
            args=[self.server_script],
        )
        
        # Connect via stdio
        (reader, writer) = await self.exit_stack.enter_async_context(
            stdio_client(params)
        )
        
        # Create MCP session
        self.session = await self.exit_stack.enter_async_context(
            ClientSession(reader, writer)
        )
        
        await self.session.initialize()
        
        # Load MCP tools using the adapter - this does all the conversion!
        self.mcp_tools = await load_mcp_tools(self.session)
        
        print(f"Connected. Loaded {len(self.mcp_tools)} MCP tools:")
        for tool in self.mcp_tools:
            print(f"  - {tool.name}: {tool.description}")
        
        # Create ReAct agent with MCP tools
        self.agent = create_agent(
            self.llm,
            self.mcp_tools,
        )
        
        print(f"\n✅ LangGraph ReAct agent ready!")
    
    async def process_query(self, query: str):
        """Process a user query through the LangGraph agent."""
        if self.agent is None:
            raise RuntimeError("Agent not connected. Call connect() first.")
        
        # Create initial state
        initial_state = {
            "messages": [HumanMessage(content=query)]
        }
        
        # Run the agent
        final_state = await self.agent.ainvoke(initial_state)
        
        # Get final response
        final_message = final_state["messages"][-1]
        response_content = final_message.content
        
        print("\nAssistant:", response_content)
        return response_content
    
    async def chat(self):
        """Interactive chat loop with conversation memory."""
        print("\n🤖 Interactive LangGraph MCP Agent. Type 'quit' to exit.")
        
        # Maintain conversation state across turns
        state = {"messages": []}
        
        while True:
            q = input("\nYou: ").strip()
            if q.lower() == "quit":
                break
            
            try:
                # Add user message to state
                state["messages"].append(HumanMessage(content=q))
                
                # Run the agent with accumulated state (memory!)
                state = await self.agent.ainvoke(state)
                
                # Print last message
                final_message = state["messages"][-1]
                print("\nAssistant:", final_message.content)
                
            except Exception as e:
                print(f"❌ Error: {e}")
                import traceback
                traceback.print_exc()
    
    async def stream_query(self, query: str):
        """Stream a response from the agent (for real-time output)."""
        if self.agent is None:
            raise RuntimeError("Agent not connected. Call connect() first.")
        
        initial_state = {"messages": [HumanMessage(content=query)]}
        
        print("\n🤖 Assistant: ", end="", flush=True)
        
        async for chunk in self.agent.astream(initial_state):
            # Stream output as it's generated
            if "messages" in chunk:
                for message in chunk["messages"]:
                    if hasattr(message, "content") and message.content:
                        print(message.content, end="", flush=True)
        
        print()  # New line after streaming
    
    async def close(self):
        """Clean up resources."""
        await self.exit_stack.aclose()


async def main():
    """Main entry point."""
    agent = LangGraphMCPAgent("mcp_server.py")
    await agent.connect()
    await agent.chat()
    await agent.close()


if __name__ == "__main__":
    asyncio.run(main())

