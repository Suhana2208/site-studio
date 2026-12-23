# Site Studio

An AI agent that turns a résumé into a portfolio, or a brochure into a company website. It fills 12 ready-made templates with your own content, and the site gets a chatbot that answers from the documents you supplied.

## Run it

You need Python 3.12 or newer.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m app
```

Then open http://localhost:8000. On macOS or Linux, use `.venv/bin/` instead of `.venv\Scripts\`.

## Choose a model

**On your own computer, free.** Install [Ollama](https://ollama.com), then:

```
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
```

**Claude, for better writing.** Sign in or set a key, then restart the studio. It uses Claude whenever it finds credentials.

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Claude Opus 5.6 keeps API data for 30 days. If its safety checks decline a request, the request is retried on another Claude model. Your documents are sent to Claude only when you use it.

Other settings are in `.env.example`.

## How it works

1. **Read** the files (`app/ingest.py`): PDF, Word, PowerPoint or text.
2. **Write** the content (`app/agent.py`, `app/schema.py`).
3. **Check** it against the files (`app/facts.py`). Contact details, figures and quotes that aren't in them are removed. Doubtful names and numbers are listed for you to check.
4. **Match** the templates (`app/catalog.py`).
5. **Prepare the chatbot** (`app/rag.py`). It finds passages by meaning and by words, then answers only from those.

To add a template, put an HTML file in `app/templates/portfolio` or `app/templates/company` and an entry in `app/catalog.py`.

## Put a site online

**Web page only** is one HTML file with its pictures, and works on any host. It has no chatbot.
**With the chatbot** is a small Python program, because the chatbot needs a server and a model. Its README.txt has the steps.

The chatbot can repeat anything in the files you upload, except email addresses and phone numbers you take off the site.

## Tests

```
.venv\Scripts\pip install pytest
.venv\Scripts\python -m pytest
```

They need no model or internet. To also try your Claude account with one small request, set `RUN_LIVE=1` first.
