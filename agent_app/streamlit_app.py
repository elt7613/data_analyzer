import streamlit as st
import sys
from pathlib import Path
import html

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent_app.agent import agent


def init_session_state() -> None:
    """Initialize multi-chat state in Streamlit session state if needed.

    We maintain a list of chats, each with its own message history, and track
    the currently active chat via an index.
    """
    if "chats" not in st.session_state:
        st.session_state["chats"] = [
            {"id": 1, "title": "Chat 1", "messages": []},
        ]
        st.session_state["active_chat_index"] = 0
        st.session_state["next_chat_id"] = 2


def render_history() -> None:
    """Render the history for the currently active chat using Streamlit's chat UI."""
    chats = st.session_state.get("chats", [])
    active_index = st.session_state.get("active_chat_index", 0)

    if not chats or active_index < 0 or active_index >= len(chats):
        return

    for msg in chats[active_index]["messages"]:
        render_message_bubble(msg["role"], msg["content"])


def render_message_bubble(role: str, content: str) -> None:
    """Render a single message as a left/right bubble, like a chat app."""
    is_user = role == "user"
    safe_html = html.escape(str(content)).replace("\n", "<br>")

    if is_user:
        # User messages on the right
        col_left, col_right = st.columns([0.2, 0.8])
        with col_right:
            st.markdown(
                f"""
                <div style="background-color:#252529;color:#FFFFFF;padding:8px 12px;border-radius:12px;
                            margin:4px 0;max-width:100%;text-align:left;
                            box-shadow:0 1px 1px rgba(0,0,0,0.1);">
                    {safe_html}
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        # Agent messages on the left
        col_left, col_right = st.columns([0.8, 0.2])
        with col_left:
            st.markdown(
                f"""
                <div style="background-color:#3b3b3f;color:#FFFFFF;padding:8px 12px;border-radius:12px;
                            margin:4px 0;max-width:100%;text-align:left;
                            box-shadow:0 1px 1px rgba(0,0,0,0.05);">
                    {safe_html}
                </div>
                """,
                unsafe_allow_html=True,
            )


def run_agent(current_chat: dict, user_input: str) -> str:
    """Run the Pydantic AI agent using the given user input and chat history.

    We build a simple text transcript from the recent messages in this chat
    so the agent can respond in a conversation-aware way without having to
    manage history itself.
    """
    # Use only the last N turns to keep the prompt size under control.
    history_messages = current_chat.get("messages", [])[-10:]
    history_lines: list[str] = []

    for msg in history_messages:
        role = msg.get("role", "user")
        prefix = "User" if role == "user" else "Assistant"
        history_lines.append(f"{prefix}: {msg.get('content', '')}")

    history_block = "\n".join(history_lines)

    if history_block:
        full_prompt = (
            "Here is the previous conversation between the user and assistant:\n"
            f"{history_block}\n\n"
            f"Now the user says: {user_input}"
        )
    else:
        full_prompt = user_input

    result = agent.run_sync(full_prompt)
    return str(result.output)


def main() -> None:
    st.set_page_config(page_title="Data Analyzer Agent", page_icon="📊", layout="wide")

    st.title("Data Analyzer Agent (Streamlit)")
    st.markdown(
        """
        Ask questions about your data model, semantic context, or graph
        relationships. This app wraps the existing Pydantic AI agent that
        uses Ollama, Qdrant, and Kuzu tools under the hood.
        """
    )

    init_session_state()

    # Sidebar: manage chat sessions
    with st.sidebar:
        st.header("Chats")

        chats = st.session_state["chats"]
        titles = [chat["title"] for chat in chats]
        current_index = st.session_state.get("active_chat_index", 0)
        current_index = min(max(current_index, 0), len(titles) - 1)

        selected_title = st.radio(
            "Select a chat",
            options=titles,
            index=current_index,
        )

        # Update active chat index based on selection
        for i, chat in enumerate(chats):
            if chat["title"] == selected_title:
                st.session_state["active_chat_index"] = i
                break

        if st.button("➕ New chat"):
            new_id = st.session_state["next_chat_id"]
            new_chat = {
                "id": new_id,
                "title": f"Chat {new_id}",
                "messages": [],
            }
            st.session_state["chats"].append(new_chat)
            st.session_state["active_chat_index"] = len(st.session_state["chats"]) - 1
            st.session_state["next_chat_id"] = new_id + 1
            st.rerun()

    # Main area: render current chat and handle input
    render_history()

    if user_input := st.chat_input("Type your question about the data..."):
        chats = st.session_state["chats"]
        active_index = st.session_state["active_chat_index"]
        current_chat = chats[active_index]

        # Store and render the user message
        current_chat["messages"].append({"role": "user", "content": user_input})
        render_message_bubble("user", user_input)

        with st.spinner("Thinking..."):
            try:
                assistant_reply = run_agent(current_chat, user_input)
            except Exception as exc:  # pragma: no cover - defensive path
                assistant_reply = f"Error while calling agent: {exc}"

        render_message_bubble("assistant", assistant_reply)

        current_chat["messages"].append(
            {"role": "assistant", "content": assistant_reply}
        )


if __name__ == "__main__":  # pragma: no cover
    main()
