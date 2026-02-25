import streamlit as st
import os
import re
from typing import Optional
import wikipedia
from langchain_community.retrievers import WikipediaRetriever
from streamlit.errors import StreamlitSecretNotFoundError


def get_secret_safe(key: str, default: str = "") -> str:
    try:
        return st.secrets.get(key, default)
    except StreamlitSecretNotFoundError:
        return default

# =============================================================================
# Settings
# =============================================================================
st.sidebar.header("⚙️ Setting")
st.sidebar.markdown("""
Instructions
1. Select a LLM model you prefer.
2. Enter your API key.
""")

model = st.sidebar.selectbox("LLM Model", ["Gemini"])
gemini_api_key = st.sidebar.text_input("Please enter your API key", type="password")
default_gemini_api_key = get_secret_safe("GOOGLE_API_KEY", "")

# =============================================================================
# Market Research Tool on Wikipedia
# =============================================================================
st.header("📃 Market Research Tool on Wikipedia")
st.markdown("""
How to use this tool?
1. Type an industry in the textbox below and click **Search**.
2. After the search results are done, you can click the results to view the related Wikipedia links.
3. If you want a summarised market research report, click the **Generate Industry Report**.
""")

retriever = WikipediaRetriever(top_k_results=5)

# =============================================================================
# Session state initialisation
# =============================================================================
if "search_submitted" not in st.session_state:
    st.session_state.search_submitted = False

# =============================================================================
# Helper functions
# =============================================================================
def submit_search():
    st.session_state.search_submitted = True

def did_you_mean(text: str) -> Optional[str]:
    """Ask Wikipedia for a spelling suggestion. Returns suggestion or None."""
    cleaned = text.strip()
    if not cleaned:
        return None
    try:
        suggestion = wikipedia.suggest(cleaned)
    except Exception:
        return None
    if not suggestion:
        return None
    # Reject if suggestion is identical to input (case-insensitive)
    if suggestion.lower() == cleaned.lower():
        return None
    return suggestion

def run_search(term: str) -> None:
    """Run a Wikipedia search and store results in session state."""
    try:
        with st.spinner("🔍 Searching Wikipedia..."):
            st.session_state.wiki_results = retriever.invoke(term)
            st.session_state.wiki_query = term
            st.session_state.pop("summary", None)
            st.session_state.pop("references", None)
    except Exception as e:
        st.error(f"Search error: {e}")

# =============================================================================
# Search box
# =============================================================================
query = st.text_input(
    "Search industry on Wikipedia",
    placeholder="Type your industry here",
    on_change=submit_search,
    key="wiki_search_input"
)
search_clicked = st.button("Search")

# Handle corrected spelling search (triggered by clicking the suggestion link)
if "spell_corrected_query" in st.session_state:
    corrected = st.session_state.pop("spell_corrected_query")
    run_search(corrected)
    st.session_state.pop("spell_suggestion", None)

elif search_clicked or st.session_state.search_submitted:
    st.session_state.search_submitted = False
    if not query:
        st.warning("⚠️ Please enter a search term first!")
    else:
        run_search(query)
        suggestion = did_you_mean(query)
        if suggestion:
            st.session_state.spell_suggestion = suggestion
        else:
            st.session_state.pop("spell_suggestion", None)

# "Did you mean?" — suggestion word is a styled hyperlink button
if st.session_state.get("spell_suggestion"):
    suggestion = st.session_state.spell_suggestion
    st.markdown(
        """
        <style>
        div.spell-link-container button {
            background: none !important;
            border: none !important;
            padding: 0 !important;
            margin: 0 !important;
            color: #1a73e8 !important;
            text-decoration: underline !important;
            cursor: pointer !important;
            font-size: 0.9rem !important;
            box-shadow: none !important;
            min-height: unset !important;
            height: auto !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    col1, col2 = st.columns([2, 8], vertical_alignment="center")
    with col1:
        st.markdown("🔤 Did you mean:")
    with col2:
        st.markdown('<div class="spell-link-container">', unsafe_allow_html=True)
        if st.button(suggestion, key="spell_btn"):
            st.session_state.spell_corrected_query = suggestion
            st.session_state.pop("spell_suggestion", None)
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

# =============================================================================
# Display search results
# =============================================================================
if "wiki_results" in st.session_state:
    docs = st.session_state.wiki_results
    if docs:
        st.write(f"### Results for: *{st.session_state.wiki_query}*")
        for i, doc in enumerate(docs, 1):
            title = doc.metadata.get("title", "No title")
            url = doc.metadata.get("source", "")
            if url:
                st.markdown(f"**{i}. [{title}]({url})**")
            else:
                st.write(f"**{i}. {title}** — URL not available")
        if len(docs) < 5:
            st.info(f"⚠️ Only {len(docs)} result(s) found. Please try another term for more results.")
    else:
        st.info("⚠️ No results found. Try a different search term.")

# =============================================================================
# Industry Report
# =============================================================================
st.header("📚 Industry Report")

if "wiki_results" in st.session_state and st.session_state.wiki_results:
    if st.button("Generate Industry Report"):
        api_key_to_use = gemini_api_key.strip() or default_gemini_api_key
        if not api_key_to_use:
            st.warning("⚠️ Please enter your API key in the setting first!")
        else:
            try:
                from langchain_google_genai import ChatGoogleGenerativeAI
                from langchain_core.messages import HumanMessage, SystemMessage

                combined_text = "\n\n".join(
                    [doc.page_content for doc in st.session_state.wiki_results]
                )

                # Build numbered reference list — OUTSIDE the for loop
                references = []
                seen_urls = set()
                for doc in st.session_state.wiki_results:
                    title = doc.metadata.get("title", "Untitled")
                    url = doc.metadata.get("source", "").strip()
                    if url and url not in seen_urls:
                        references.append((title, url))
                        seen_urls.add(url)

                st.session_state.references = references
                numbered_sources = "\n".join(
                    [f"[{i}] {title}: {url}" for i, (title, url) in enumerate(references, 1)]
                )

                llm = ChatGoogleGenerativeAI(
                    model="gemini-2.0-flash",
                    google_api_key=api_key_to_use
                )

                messages = [
                    SystemMessage(content=(
                        "You are a professional market researcher. "
                        "Summarize the provided content into a concise market research report. "
                        "The report must have less than 500 words. The report should include: Definition and Scope, "
                        "SWOT analysis of the market, current market trends and insights, "
                        "key players, relevant facts, and conclusions. "
                        "You must cite sources inline using footnote numbers like ¹ ² ³ that correspond to the numbered sources provided. "
                        "Place the footnote number immediately after the relevant sentence."
                    )),
                    HumanMessage(content=(
                        f"Sources:\n{numbered_sources}\n\n"
                        f"Wikipedia content:\n{combined_text}\n\n"
                        "Write the market research report with inline footnote citations."
                    ))
                ]

                with st.spinner("Generating market research report with Gemini..."):
                    response = llm.invoke(messages)
                    st.session_state.summary = response.content

            except Exception as e:
                error_text = str(e)
                if "RESOURCE_EXHAUSTED" in error_text or "429" in error_text:
                    retry_match = re.search(r"retry in ([0-9.]+)s", error_text, re.IGNORECASE)
                    retry_msg = f" Retry after about {retry_match.group(1)} seconds." if retry_match else ""
                    st.error(f"Gemini API quota/rate limit reached (429 RESOURCE_EXHAUSTED).{retry_msg}")
                    st.info(
                        "This usually means the API key has no available quota or billing is not enabled. "
                        "Check Gemini API usage limits and billing for this key, or use another key/project."
                    )
                else:
                    st.error(f"Failed to generate report: {error_text}")

# =============================================================================
# Display summary
# =============================================================================
if "summary" in st.session_state:
    escaped_summary = st.session_state.summary.replace("$", r"\$")
    st.markdown(escaped_summary)
    if st.session_state.get("references"):
        st.markdown("---")
        st.markdown("**References**")
        for idx, (title, url) in enumerate(st.session_state.references, 1):
            st.markdown(f"{idx}. {title}. [{url}]({url})")
    st.caption(f"Word count: {len(st.session_state.summary.split())} | Powered by Gemini 2.0 Flash")