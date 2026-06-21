import asyncio
from contextlib import AsyncExitStack
from typing import Any

import httpx
from openai import OpenAI

from client import MCPClient
from dotenv import load_dotenv
import os

load_dotenv()

GEMINI_MODEL = "gemini-2.5-flash"  # ניתן לשנות למודל אחר לפי הצורך


class ChatHost:
    def __init__(self):
        self.mcp_clients: list[MCPClient] = [MCPClient("./weather_USA.py"),MCPClient("./weather_Israel.py")]
        self.tool_clients: dict[str, tuple[MCPClient, str]] = {}
        self.clients_connected = False
        self.exit_stack = AsyncExitStack()

        # Google AI Studio – OpenAI-compatible endpoint עם verify=False
        transport = httpx.HTTPTransport(verify=False)
        http_client = httpx.Client(transport=transport)

        self.client = OpenAI(
            api_key=os.environ.get("GEMINI_API_KEY"),
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            http_client=http_client,
        )

    async def connect_mcp_clients(self):
        """Connect all configured MCP clients once."""
        if self.clients_connected:
            return

        for client in self.mcp_clients:
            if client.session is None:
                await client.connect_to_server()

        if not self.mcp_clients:
            raise RuntimeError("No MCP clients are connected")

        self.clients_connected = True

    async def get_available_tools(self) -> list[dict[str, Any]]:
        """Collect tools from all MCP clients and map them back to their owner."""
        await self.connect_mcp_clients()
        self.tool_clients = {}
        available_tools: list[dict[str, Any]] = []

        for client in self.mcp_clients:
            if client.session is None:
                print(f"Warning: MCP client {client.client_name} is not connected, skipping")
                continue

            try:
                response = await client.session.list_tools()
                for tool in response.tools:
                    exposed_name = f"{client.client_name}__{tool.name}"
                    if exposed_name in self.tool_clients:
                        raise RuntimeError(f"Duplicate tool name detected: {exposed_name}")

                    self.tool_clients[exposed_name] = (client, tool.name)
                    # OpenAI tool format
                    available_tools.append(
                        {
                            "type": "function",
                            "function": {
                                "name": exposed_name,
                                "description": f"[{client.client_name}] {tool.description}",
                                "parameters": tool.inputSchema,
                            },
                        }
                    )
            except Exception as e:
                print(f"Warning: Failed to get tools from {client.client_name}: {str(e)}")
                continue

        if not available_tools:
            raise RuntimeError("No tools available from any MCP client")

        return available_tools

    async def process_query(self, query: str) -> str:
       # הוספת הנחיית מערכת (System Prompt)
        messages = [
            {"role": "system", "content": "You are a helpful assistant. If you need coordinates for a location to get the weather, use your internal knowledge to estimate the approximate latitude and longitude of the city without asking the user."},
            {"role": "user", "content": query}
        ]
        available_tools = await self.get_available_tools()
        final_text = []

        while True:
            response = self.client.chat.completions.create(
                model=GEMINI_MODEL,
                max_tokens=1000,
                messages=messages,
                tools=available_tools,
            )

            message = response.choices[0].message
            saw_tool_use = False
            tool_results = []

            # טקסט רגיל
            if message.content:
                final_text.append(message.content)

            # הוספת תשובת המודל להיסטוריה
            messages.append(message)

            # טיפול בקריאות לכלים
            if message.tool_calls:
                saw_tool_use = True
                for tool_call in message.tool_calls:
                    tool_name = tool_call.function.name
                    import json
                    tool_args = json.loads(tool_call.function.arguments)

                    if tool_name not in self.tool_clients:
                        raise RuntimeError(f"Unknown tool requested by model: {tool_name}")

                    client, original_tool_name = self.tool_clients[tool_name]
                    if client.session is None:
                        raise RuntimeError(f"MCP client {client.client_name} is not connected")

                    result = await client.session.call_tool(original_tool_name, tool_args)
                    final_text.append(f"[Calling tool {tool_name} with args {tool_args}]")

                    # תוצאת הכלי – OpenAI format
                    result_content = (
                        result.content[0].text
                        if result.content and hasattr(result.content[0], "text")
                        else str(result.content)
                    )
                    tool_results.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": result_content,
                        }
                    )

            if not saw_tool_use:
                break

            messages.extend(tool_results)

        return "\n".join(final_text)

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print("\nMCP Client Started!")
        print("Type your queries or 'quit' to exit.")

        while True:
            try:
                query = input("\nQuery: ").strip()

                if query.lower() == "quit":
                    break

                response = await self.process_query(query)
                print("\n" + response)

            except Exception as e:
                print(f"\nchat_loop Error: {str(e)}")

    async def cleanup(self):
        """Clean up resources"""
        for client in reversed(self.mcp_clients):
            await client.cleanup()
        await self.exit_stack.aclose()


async def main():
    host = ChatHost()
    try:
        await host.chat_loop()
    finally:
        await host.cleanup()


if __name__ == "__main__":
    asyncio.run(main())