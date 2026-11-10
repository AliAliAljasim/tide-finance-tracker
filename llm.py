"""Local LLM client (Ollama) shared by parsing.py, categorization.py and assistant.py.

Talks to a local Ollama server over its HTTP API using structured outputs:
the JSON schema is passed as `format`, so the model is constrained to return
a JSON object matching it. Nothing leaves the machine.

Config:
  OLLAMA_HOST   - server address, default http://127.0.0.1:11434. Set it to
                  an empty string to turn the AI step off (the tests do this).
  OLLAMA_MODEL  - model tag, default qwen2.5:7b (~5 GB RAM on CPU).
  OLLAMA_ASSISTANT_MODEL - model for the chat assistant only (assistant.py),
                  defaults to OLLAMA_MODEL. On CPU a smaller model such as
                  qwen2.5:3b answers several times faster; parsing keeps the
                  larger, more accurate one.
  OLLAMA_KEEP_ALIVE - how long Ollama keeps a model in memory after a call,
                  default 30m (Ollama's own default is 5m, after which the
                  next question pays the 1-2 minute load again).
"""
import json
import os
import urllib.error
import urllib.request

DEFAULT_HOST = 'http://127.0.0.1:11434'
DEFAULT_MODEL = 'qwen2.5:7b'
DEFAULT_KEEP_ALIVE = '30m'
TIMEOUT_SECONDS = 300  # CPU inference on a long statement can take a while


class LLMUnavailable(Exception):
    """No Ollama server configured or reachable."""


class LLMError(Exception):
    """The server was reachable but the call failed or returned bad output."""


def _host():
    host = os.environ.get('OLLAMA_HOST', DEFAULT_HOST).strip()
    if host and '://' not in host:
        host = 'http://' + host  # the ollama CLI accepts bare "host:port"
    return host.rstrip('/')


def structured_chat(prompt, schema):
    """Returns the model's reply parsed as a dict matching `schema`."""
    return chat([{'role': 'user', 'content': prompt}], schema)


def chat(messages, schema, temperature=0, num_ctx=None, model=None):
    """Multi-turn version of structured_chat: `messages` is a list of
    {'role': 'system'|'user'|'assistant', 'content': str}. `num_ctx` raises
    the context window when the prompt is long (Ollama defaults small).
    `model` overrides OLLAMA_MODEL for this call."""
    host = _host()
    if not host:
        raise LLMUnavailable('OLLAMA_HOST is empty')

    options = {'temperature': temperature}
    if num_ctx:
        options['num_ctx'] = num_ctx
    body = json.dumps({
        'model': model or os.environ.get('OLLAMA_MODEL') or DEFAULT_MODEL,
        'messages': messages,
        'keep_alive': os.environ.get('OLLAMA_KEEP_ALIVE') or DEFAULT_KEEP_ALIVE,
        'format': schema,
        'stream': False,
        'options': options,
    }).encode()
    req = urllib.request.Request(host + '/api/chat', data=body,
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as e:
        raise LLMError(f'Ollama returned HTTP {e.code}: {e.read().decode(errors="replace")[:200]}')
    except urllib.error.URLError as e:
        raise LLMUnavailable(f'Could not reach Ollama at {host}: {e.reason}')
    except (TimeoutError, ValueError) as e:
        raise LLMError(f'Ollama call failed: {e}')

    try:
        return json.loads(payload['message']['content'])
    except (KeyError, TypeError, ValueError) as e:
        raise LLMError(f'Ollama returned an unexpected response: {e}')
