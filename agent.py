import asyncio
import os
import json
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from langfuse.openai import AsyncOpenAI  # Use LangFuse's OpenAI wrapper
from dotenv import load_dotenv

load_dotenv()  # loads OPENAI_API_KEY from .env


class MCPAgent:
    def __init__(self, server_script="mcp_server.py", model="gpt-4o-mini"):
        self.server_script = server_script
        self.model = model  # Single source of truth for model name
        self.session: ClientSession | None = None
        self.exit_stack = AsyncExitStack()
        # LangFuse wrapper automatically traces all OpenAI calls
        self.llm = AsyncOpenAI()

    async def connect(self):
        """Start MCP server via stdio and open a session."""
        params = StdioServerParameters(
            command="python",
            args=[self.server_script],
        )

        # Start server via stdio transport
        (reader, writer) = await self.exit_stack.enter_async_context(
            stdio_client(params)
        )

        # Create MCP session
        self.session = await self.exit_stack.enter_async_context(
            ClientSession(reader, writer)
        )

        await self.session.initialize()

        # Fetch available tools
        response = await self.session.list_tools()
        self.tools = response.tools
        print("Connected. Tools:", [t.name for t in self.tools])

    async def call_llm(self, messages, tools):
        """Call OpenAI with tool-enabled messages."""
        # LangFuse wrapper automatically traces this call
        response = await self.llm.chat.completions.create(
            model=self.model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
        )
        
        return response

    async def process_query(self, query: str):
        """Main loop: send query → handle tool calls → stream results."""
        if self.session is None:
            raise RuntimeError("MCP session not connected")

        messages = [
            {"role": "user", "content": query}
        ]

        # Convert MCP tool schema → OpenAI tool schema
        tools_for_openai = []
        for t in self.tools:
            tools_for_openai.append({
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description or "",
                    "parameters": t.inputSchema,   # already JSONSchema
                },
            })

        # First call (automatically traced by LangFuse)
        response = await self.call_llm(messages, tools_for_openai)

        while True:
            choice = response.choices[0]
            msg = choice.message

            # Normal LLM response (no tools)
            if not msg.tool_calls:
                print("\nAssistant:", msg.content)
                return msg.content

            # Tool calls exist → handle them
            for tool_call in msg.tool_calls:
                tool_name = tool_call.function.name
                tool_args = tool_call.function.arguments

                print(f"\n[Tool request] {tool_name}({tool_args})")

                # tool_args is JSON string → convert to Python dict
                parsed_args = json.loads(tool_args) if tool_args else {}

                result = await self.session.call_tool(tool_name, parsed_args)
                
                # Extract text from MCP response (result.content is a list of content objects)
                tool_result_text = ""
                if result.content:
                    for content_item in result.content:
                        if hasattr(content_item, 'text'):
                            tool_result_text += content_item.text
                        elif isinstance(content_item, str):
                            tool_result_text += content_item

                messages.append({
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": msg.tool_calls,
                })

                # Send tool result back to the LLM
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_result_text,
                })

                # Call LLM again (automatically traced by LangFuse)
                response = await self.call_llm(messages, tools_for_openai)

    async def chat(self):
        print("\nInteractive MCP Agent. Type 'quit' to exit.")
        while True:
            q = input("You: ").strip()
            if q.lower() == "quit":
                break
            try:
                await self.process_query(q)
            except Exception as e:
                print("Error:", e)

    async def close(self):
        await self.exit_stack.aclose()


async def main():
    agent = MCPAgent("mcp_server.py")
    await agent.connect()
    await agent.chat()
    await agent.close()


if __name__ == "__main__":
    asyncio.run(main())
